"""Run the LTS cascade from canonical LPS inputs."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from lps.funds_in_scope import load_fund_scope_rows, validate_scope_covers_positions
from lfs.final.publication import has_formation_provenance
from lfs.layout import purpose_intent_path
from lfs.reviewed_capital import load_reviewed_capital, reviewed_capital_path
from core.hashing import sha256_file
from core.persistence import write_text_atomic
from lps.position_persistence import read_positions
from lps.positions import validate_physical_book
from lps.transaction_persistence import read_transactions

from .allocation_cascade import (
    AllocationCascade,
    build_allocation_cascade,
    build_folio_directory,
    export_cascade_review_csv,
    export_materialized_transition_rows,
    materialized_transition_rows,
)
from .execution_playbook import (
    ExecutionPlaybookRow,
    build_execution_playbook,
    execution_playbook_csv_rows,
    export_execution_playbook_csv,
    format_redemption_summary,
)
from .tax_preflight import investor_tax_from_slices, render_tax_preflight
from .additional_investment import AdditionalInvestment, export_additional_investments_csv
from .monthly_investment import build_monthly_investments, export_monthly_investments_csv, load_monthly_commitments
from .current_input import CurrentInput, classify_current_positions
from .formation_intent import build_formation_intent, _purpose_capital_from_positions
from .fund_metadata import FundClassification, classify_scope_row
from .models import TargetFormation
from .purchase_constraints import KINDS, assess_amount, load_purchase_rules, purchase_preflight
from .position_bridge import LtsPosition, bridge_positions

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_PURPOSES_PATH = purpose_intent_path(DATA_DIR)
DEFAULT_POSITIONS_PATH = DATA_DIR / "lps" / "positions.csv"
DEFAULT_TRANSACTIONS_PATH = DATA_DIR / "lps" / "transactions.csv"
DEFAULT_PURPOSE_SUMMARIES_PATH = DATA_DIR / "lfs" / "purpose_summaries.csv"
DEFAULT_FUND_SCOPE_PATH = DATA_DIR / "lps" / "funds_in_scope.csv"
DEFAULT_LTS_ROOT = DATA_DIR / "lts"
DEFAULT_TRANSITION_MANIFEST_PATH = DATA_DIR / "lps" / "transition_manifest.json"
DEFAULT_PURCHASE_CONSTRAINTS_PATH = DATA_DIR / "lps" / "purchase_constraints.csv"

TRANSITION_CONTRACT_VERSION = 10

ACTIVE_ARTIFACTS = (
    "materialized_transition_slices.csv",
    "cascade_review.csv",
    "execution_playbook.csv",
    "tax_preflight_report.txt",
    "additional_investment_plan.csv",
    "monthly_sip_plan.csv",
    "manifest.json",
)


@dataclass(frozen=True)
class LtsRunResult:
    positions: tuple[LtsPosition, ...]
    current_input: CurrentInput
    formation: TargetFormation
    cascade: AllocationCascade
    as_of: date | None
    lot_locks_applied: bool
    slice_rows: tuple[dict[str, str], ...]
    playbook: tuple[ExecutionPlaybookRow, ...]
    reviewed_capital_sha256: str | None = None
    monthly_investments: tuple[AdditionalInvestment, ...] = ()
    source_hashes: dict[str, str] = field(default_factory=dict)
    purchase_preflight: dict | None = None


def _scope_classifications(
    fund_scope_path: Path,
    active_isins: set[str],
    *,
    positions_path: Path,
) -> dict[str, FundClassification] | None:
    """Return classifications when the scope file covers this book.

    A fixture book pointed at the production scope is left unlocked. A
    production book with a missing ISIN is an error.
    """
    if not fund_scope_path.is_file():
        if positions_path == DEFAULT_POSITIONS_PATH:
            raise ValueError(f"Fund scope file is missing: {fund_scope_path}")
        return None
    scope_rows = load_fund_scope_rows(fund_scope_path)
    scope_by_isin = {row["isin"]: row for row in scope_rows}
    try:
        validate_scope_covers_positions(scope_by_isin.keys(), active_isins)
    except ValueError:
        # Preserve the pre-existing fixture replay path only when it points
        # at the unrelated default scope. An explicitly supplied scope must cover the book.
        if positions_path != DEFAULT_POSITIONS_PATH and fund_scope_path == DEFAULT_FUND_SCOPE_PATH:
            return None
        raise
    return {
        isin: classify_scope_row(scope_by_isin[isin])
        for isin in sorted(active_isins)
    }


def run_lts_transition(
    *,
    purposes_path: Path = DEFAULT_PURPOSES_PATH,
    positions_path: Path = DEFAULT_POSITIONS_PATH,
    transactions_path: Path = DEFAULT_TRANSACTIONS_PATH,
    purpose_summaries_path: Path = DEFAULT_PURPOSE_SUMMARIES_PATH,
    fund_scope_path: Path = DEFAULT_FUND_SCOPE_PATH,
    as_of: date | None = None,
    allow_legacy_current_capital: bool = False,
    purchase_constraints_path: Path | None = None,
) -> LtsRunResult:
    sources = {
        "positions": positions_path, "transactions": transactions_path,
        "purpose_intent": purposes_path, "final_summary": purpose_summaries_path,
        "reviewed_capital": reviewed_capital_path(purpose_summaries_path.parent),
        "fund_scope": fund_scope_path,
    }
    if purchase_constraints_path is None and positions_path == DEFAULT_POSITIONS_PATH:
        purchase_constraints_path = DEFAULT_PURCHASE_CONSTRAINTS_PATH
    if purchase_constraints_path is not None:
        sources["purchase_constraints"] = purchase_constraints_path
    source_hashes = {name: sha256_file(path) for name, path in sources.items() if path.is_file()}
    persisted_positions = read_positions(positions_path)
    current_input = classify_current_positions(persisted_positions)
    current_positions = bridge_positions(list(current_input.active_positions))
    active_isins = {position.id.isin for position in current_input.active_positions}
    classifications = _scope_classifications(
        fund_scope_path,
        active_isins,
        positions_path=positions_path,
    )
    if positions_path == DEFAULT_POSITIONS_PATH and not transactions_path.is_file():
        raise FileNotFoundError("Production LTS requires the Transaction ledger for lot locks.")
    lot_locks_applied = classifications is not None and transactions_path.is_file()
    valuation_date = as_of
    if lot_locks_applied and valuation_date is None:
        valuation_date = date.fromisoformat(_infer_as_of(purpose_summaries_path))
    publication = reviewed_capital_path(purpose_summaries_path.parent)
    reviewed = None
    reviewed_hash = None
    additional_capital = Decimal("0")
    if not publication.is_file() and allow_legacy_current_capital:
        if has_formation_provenance(purpose_summaries_path.parent.parent):
            raise ValueError("Missing reviewed capital for an existing Formation; legacy mode is not applicable.")
        # A missing new-contract publication is not a legacy archive.
        # Fixture callers without an as-of retain their explicit legacy path.
        legacy_as_of = valuation_date.isoformat() if valuation_date is not None else None
        if legacy_as_of is not None:
            state_path = purpose_summaries_path.parent.parent.parent / "output" / "purpose_staging" / legacy_as_of / "staging_state.json"
            if state_path.is_file():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if state.get("status") != "COMMITTED" or state.get("schema_version", 0) >= 3:
                    raise ValueError("Missing reviewed capital for an existing review; legacy mode is not applicable.")
    use_reviewed_capital = publication.is_file() or not allow_legacy_current_capital
    if use_reviewed_capital:
        if not publication.is_file():
            raise FileNotFoundError("Committed reviewed capital missing; complete Purpose Staging or explicitly request legacy CURRENT capital.")
        summary_as_of = _infer_as_of(purpose_summaries_path)
        if valuation_date is not None and valuation_date.isoformat() != summary_as_of:
            raise ValueError("Transition as-of differs from FINAL summary.")
        valuation_date = date.fromisoformat(summary_as_of)
        workspace = purpose_summaries_path.parent.parent.parent / "output" / "purpose_staging" / summary_as_of / "staging_state.json"
        if workspace.is_file() and json.loads(workspace.read_text(encoding="utf-8")).get("status") != "COMMITTED":
            raise ValueError("Purpose Staging has an uncommitted review.")
    # Physical facts must agree before deriving lots or planning any trades.
    # Hash stability alone does not establish consistency between two files:
    # interrupted CAS publication can leave each file stable but mismatched.
    transactions = read_transactions(transactions_path) if lot_locks_applied else None
    if transactions is not None:
        if any(t.units and t.transaction_date > valuation_date for t in transactions):
            raise ValueError("Transaction evidence extends beyond the transition boundary; reconcile LPS before planning.")
        validate_physical_book(
            persisted_positions, transactions,
            mismatch_message="Position units disagree with the Transaction ledger; reconcile LPS before planning.",
        )
    if use_reviewed_capital:
        reviewed = load_reviewed_capital(
            publication, as_of=summary_as_of, purposes_path=purposes_path,
            positions_path=positions_path, summary_path=purpose_summaries_path,
            current=_purpose_capital_from_positions(current_input.active_positions),
            transactions_path=transactions_path, fund_scope_path=fund_scope_path,
            require_formation_evidence=positions_path == DEFAULT_POSITIONS_PATH,
        )
        additional_capital = sum(reviewed.values(), Decimal("0")) - sum(_purpose_capital_from_positions(current_input.active_positions).values(), Decimal("0"))
        reviewed_hash = sha256_file(publication)
    formation = build_formation_intent(
        purposes_path=purposes_path,
        positions_path=positions_path,
        purpose_summaries_path=purpose_summaries_path,
        current_positions=current_input.active_positions,
        reviewed_capital=reviewed,
        additional_capital=additional_capital,
    )
    cascade = build_allocation_cascade(
        current_positions,
        formation,
        transactions=transactions,
        classifications=classifications if lot_locks_applied else None,
        as_of=valuation_date if lot_locks_applied else None,
        existing_positions=persisted_positions,
        additional_capital=additional_capital,
    )
    # A legacy replay has no reviewed monthly commitment authority.
    monthly_investments = (
        build_monthly_investments(
            formation, load_monthly_commitments(purposes_path), cascade.slices,
            build_folio_directory(persisted_positions), cascade.additional_investments,
        ) if reviewed_hash is not None else ()
    )
    # Use the same validated execution quantities for every consumer.
    slice_rows = materialized_transition_rows(cascade.materialized_slices)
    playbook = build_execution_playbook(slice_rows)
    preflight = None
    if purchase_constraints_path is not None:
        if valuation_date is None:
            valuation_date = date.fromisoformat(_infer_as_of(purpose_summaries_path))
        preflight = purchase_preflight(
            rules=load_purchase_rules(purchase_constraints_path), as_of=valuation_date,
            slices=cascade.slices, additional=cascade.additional_investments,
            monthly=monthly_investments, existing_positions=persisted_positions,
            playbook=playbook,
        )
    if source_hashes != {name: sha256_file(path) for name, path in sources.items() if path.is_file()}:
        raise ValueError("LTS source evidence changed during planning.")
    return LtsRunResult(
        positions=tuple(current_positions),
        current_input=current_input,
        formation=formation,
        cascade=cascade,
        as_of=valuation_date,
        lot_locks_applied=lot_locks_applied,
        slice_rows=slice_rows,
        playbook=playbook,
        reviewed_capital_sha256=reviewed_hash,
        monthly_investments=monthly_investments,
        source_hashes=source_hashes,
        purchase_preflight=preflight,
    )


def _infer_as_of(purpose_summaries_path: Path) -> str:
    with purpose_summaries_path.open("r", encoding="utf-8", newline="") as handle:
        rows = csv.DictReader(handle)
        values = {str(row.get("as_of", "")).strip() for row in rows}
    values.discard("")
    if len(values) != 1:
        raise ValueError(
            f"Expected exactly one non-blank as_of value in {purpose_summaries_path}; found {sorted(values)}."
        )
    return values.pop()


def _write_text(destination: Path, text: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(destination)


def _portfolio_value(result: LtsRunResult) -> Decimal:
    return sum((item.market_value for item in result.cascade.slices), Decimal("0"))


def _write_manifest(
    result: LtsRunResult,
    destination: Path,
    *,
    as_of: str,
    artifacts: dict[str, str],
) -> None:
    locked = [item for item in result.cascade.slices if item.locked]
    payload = {
        "contract": "LTS_TRANSITION",
        "contract_version": TRANSITION_CONTRACT_VERSION,
        "as_of": as_of,
        "position_count": len(result.positions),
        "slice_count": len(result.cascade.slices),
        "review_count": len(result.cascade.review),
        "locked_slice_count": len(locked),
        "lot_locks_applied": result.lot_locks_applied,
        "capital_source": "reviewed" if result.reviewed_capital_sha256 else "legacy_current",
        "reviewed_capital_sha256": result.reviewed_capital_sha256,
        "portfolio_market_value": format(_portfolio_value(result), "f"),
        "additional_capital": format(sum((row.amount for row in result.cascade.additional_investments), Decimal("0")), "f"),
        "additional_investment_count": len(result.cascade.additional_investments),
        "monthly_sip_total": format(sum((row.amount for row in result.monthly_investments), Decimal("0")), "f"),
        "monthly_sip_line_count": len(result.monthly_investments),
        "target_capital": format(sum({row.purpose: row.target_capital for row in result.formation.rows}.values(), Decimal("0")), "f"),
        "source_hashes": result.source_hashes,
        "artifact_hashes": {name: sha256_file(destination.parent / filename) for name, filename in artifacts.items() if name != "manifest"},
        "artifacts": artifacts,
    }
    if result.purchase_preflight is not None:
        payload["purchase_preflight"] = result.purchase_preflight
    _write_text(destination, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def persist_lts_artifacts(
    result: LtsRunResult,
    *,
    as_of: str,
    lts_root: Path = DEFAULT_LTS_ROOT,
    transactions_path: Path = DEFAULT_TRANSACTIONS_PATH,
    fund_scope_path: Path = DEFAULT_FUND_SCOPE_PATH,
) -> dict[str, Path]:
    """Write the cascade book, its playbook, the tax sheet, and the manifest."""
    if not as_of.strip():
        raise ValueError("as_of must be non-blank.")
    slices_path = lts_root / "materialized_transition_slices.csv"
    review_path = lts_root / "cascade_review.csv"
    playbook_path = lts_root / "execution_playbook.csv"
    tax_path = lts_root / "tax_preflight_report.txt"
    manifest_path = lts_root / "manifest.json"

    _write_text(slices_path, export_materialized_transition_rows(result.slice_rows))
    _write_text(review_path, export_cascade_review_csv(result.cascade.review))

    write_text_atomic(playbook_path, export_execution_playbook_csv(result.playbook))
    artifacts = {
        "materialized_transition_slices": slices_path.name,
        "cascade_review": review_path.name,
        "execution_playbook": playbook_path.name,
    }
    written = {
        "materialized_transition_slices": slices_path,
        "cascade_review": review_path,
        "execution_playbook": playbook_path,
    }
    if result.lot_locks_applied:
        tax_report = render_tax_preflight(investor_tax_from_slices(
            result.slice_rows,
            transactions_path=transactions_path,
            fund_scope_path=fund_scope_path,
            as_of=date.fromisoformat(as_of),
        ))
        _write_text(tax_path, tax_report)
        artifacts["tax_preflight_report"] = tax_path.name
        written["tax_preflight_report"] = tax_path
    investment_path = lts_root / "additional_investment_plan.csv"
    if result.cascade.additional_investments:
        _write_text(investment_path, export_additional_investments_csv(result.cascade.additional_investments))
        artifacts["additional_investment_plan"] = investment_path.name
        written["additional_investment_plan"] = investment_path
    else:
        investment_path.unlink(missing_ok=True)
    monthly_path = lts_root / "monthly_sip_plan.csv"
    if result.monthly_investments:
        _write_text(monthly_path, export_monthly_investments_csv(result.monthly_investments))
        artifacts["monthly_sip_plan"] = monthly_path.name
        written["monthly_sip_plan"] = monthly_path
    else:
        monthly_path.unlink(missing_ok=True)
    artifacts["manifest"] = manifest_path.name
    _write_manifest(result, manifest_path, as_of=as_of, artifacts=artifacts)
    written["manifest"] = manifest_path
    return written


def _print_runner_and_lock_audit() -> None:
    """Print the runner and tax-lock inspection. This does not validate."""
    print(
        "\n".join([
            "LTS runner topology",
            "  Executable entry point: python -m lts.runner (python/lts/runner.py).",
            "  python/lts has no __main__.py.",
            "",
            "STCG and ELSS tax-lock inspection",
            "  The cascade is the only allocation path:",
            "  - Equity STCG: a lot is locked when (as_of - acquired).days <= 365,",
            "    including the 365th day. ELSS: a lot is locked while as_of is",
            "    strictly before the third anniversary. The anniversary day itself",
            "    is unlocked. Debt and other asset classes are not locked.",
            "  - Locked units are split onto portions with locked=True.",
            "  - Those portions are drafted as disposition=RETAIN. REDEEM drafts",
            "    are built only from unlocked, non-chosen portions and carry locked=False.",
            "  - The cascade rejects a locked slice that is not RETAIN.",
            "  Calling the cascade without transactions marks the whole holding",
            "  unlocked. This runner supplies transactions when the fund scope",
            "  covers the book.",
            "",
        ])
    )


def _proposal_orders(lines) -> list[dict[str, object]]:
    reader = csv.DictReader(lines)
    required = (
        "source_investor",
        "source_folio",
        "source_isin",
        "units_to_redeem",
        "target_investor",
        "target_folio",
        "target_isin",
        "target_slice",
        "purpose",
    )
    missing = [field for field in required if field not in (reader.fieldnames or ())]
    if missing:
        raise ValueError(
            f"playbook is missing columns: {', '.join(missing)}"
        )
    return _orders_from_playbook_rows(reader)


def _orders_from_playbook_rows(rows) -> list[dict[str, object]]:
    orders: list[dict[str, object]] = []
    for index, row in enumerate(rows, start=1):
        if "order_id" in row and row["order_id"] != f"ORD-{index:03d}":
            raise ValueError("Playbook order ID does not match the canonical sequence.")
        orders.append({
            "order_id": row.get("order_id") or f"ORD-{index:03d}",
            "source_investor": row["source_investor"],
            "source_folio": row["source_folio"],
            "source_isin": row["source_isin"],
            "units_to_redeem": row["units_to_redeem"],
            "target_investor": row["target_investor"],
            "target_folio": row["target_folio"],
            "target_isin": row["target_isin"],
            "target_slice": row["target_slice"],
            "purpose": row["purpose"],
            "status": "PENDING",
            "settled_at": None,
        })

    return orders


def _existing_proposal_matches(destination, as_of, contract_version, orders) -> bool:
    if destination.is_file():
        existing = json.loads(destination.read_text(encoding="utf-8"))
        previous = existing.get("orders")
        if not isinstance(previous, list):
            raise ValueError("Invalid existing transition manifest; resolve before replacement.")
        if previous:
            # A rerun of exactly the same proposal is a no-op, not a reset.
            keys = tuple(k for k in orders[0] if k not in ("status", "settled_at")) if orders else ()
            if (keys and existing.get("as_of") == as_of
                    and existing.get("contract_version") == contract_version
                    and [{k: o.get(k) for k in keys} for o in previous]
                    == [{k: o.get(k) for k in keys} for o in orders]):
                return True
            raise ValueError("Existing transition orders must be reviewed and archived before replacing the manifest.")
    return False


def write_transition_manifest(
    *,
    lts_manifest_path: Path,
    playbook_path: Path,
    destination: Path,
) -> Path:
    """Write the LPS transition manifest from the LTS manifest and playbook.

    ``as_of`` and ``contract_version`` are copied from the LTS manifest file.
    Every playbook row becomes a ``PENDING`` order.
    """
    payload = json.loads(lts_manifest_path.read_text(encoding="utf-8"))
    as_of = payload.get("as_of")
    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError(f"LTS manifest has no as_of date: {lts_manifest_path}")
    date.fromisoformat(as_of)
    contract_version = payload.get("contract_version")
    if isinstance(contract_version, bool) or not isinstance(contract_version, int):
        raise ValueError(
            f"LTS manifest contract_version must be an integer: {lts_manifest_path}"
        )

    with playbook_path.open(newline="", encoding="utf-8") as handle:
        orders = _proposal_orders(handle)

    return _publish_transition_manifest(destination, as_of, contract_version, orders)


def _publish_transition_manifest(destination: Path, as_of: str, contract_version: int, orders) -> Path:
    document = {
        "as_of": as_of,
        "manifest_id": f"MAN-{as_of}-01",
        "contract_version": contract_version,
        "orders": orders,
    }
    if _existing_proposal_matches(destination, as_of, contract_version, orders):
        return destination
    _write_text(destination, json.dumps(document, indent=2) + "\n")
    return destination


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", help="Optional valuation boundary; normally inferred from LFS summaries.")
    parser.add_argument("--legacy-current-capital", action="store_true", help="Explicitly use CURRENT capital for a pre-reviewed-capital archive when no publication exists.")
    parser.add_argument("--purchase-constraints", type=Path, default=DEFAULT_PURCHASE_CONSTRAINTS_PATH,
                        help="Dated reviewed scheme rules for the selected execution channel.")
    parser.add_argument("--check-investment", nargs=3, metavar=("ISIN", "KIND", "AMOUNT"),
                        help="Check one actual purchase tranche (INITIAL, ADDITIONAL or MONTHLY_SIP); requires --as-of.")
    return parser


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    if args.check_investment:
        isin, kind, raw = args.check_investment
        if not args.as_of or kind not in KINDS:
            parser.error("--check-investment requires --as-of and INITIAL, ADDITIONAL or MONTHLY_SIP")
        result = assess_amount(load_purchase_rules(args.purchase_constraints), isin=isin,
                               kind=kind, amount=Decimal(raw), as_of=date.fromisoformat(args.as_of))
        print(json.dumps(result, indent=2))
        if result["status"] != "COMPLIANT":
            raise SystemExit(1)
        return
    _print_runner_and_lock_audit()
    inferred_as_of = _infer_as_of(DEFAULT_PURPOSE_SUMMARIES_PATH)
    if args.as_of is not None and args.as_of != inferred_as_of:
        raise ValueError(
            f"Explicit --as-of {args.as_of} disagrees with the LFS summary boundary {inferred_as_of}."
        )
    result = run_lts_transition(as_of=date.fromisoformat(inferred_as_of), allow_legacy_current_capital=args.legacy_current_capital,
                                purchase_constraints_path=args.purchase_constraints)
    print(f"Capital source: {'reviewed' if result.reviewed_capital_sha256 else 'legacy CURRENT'}")
    # Protect the outstanding order book BEFORE overwriting reviewed LTS artifacts.
    orders = _orders_from_playbook_rows(execution_playbook_csv_rows(result.playbook))
    _existing_proposal_matches(DEFAULT_TRANSITION_MANIFEST_PATH, inferred_as_of,
                               TRANSITION_CONTRACT_VERSION, orders)
    written = persist_lts_artifacts(result, as_of=inferred_as_of)
    if result.purchase_preflight is not None:
        print(f"Purchase preflight: {result.purchase_preflight['status']}")
        for check in result.purchase_preflight["checks"]:
            if check["status"] != "COMPLIANT":
                print(f"  REVIEW {check['path']} {check['reference']} {check['investor']} "
                      f"{check['isin']} {check['kind']}: {check['amount']} — {check['status']}; "
                      f"permitted below={check['permitted_at_or_below']}, above={check['permitted_at_or_above']}")
        print("Proposals are not execution approvals. Review all purchase constraints and recheck actual amounts before execution.")
    print(f"Lot locks applied: {result.lot_locks_applied}")
    print(f"Positions: {len(result.positions)}")
    print(f"Slices: {len(result.cascade.slices)}")
    print(f"Cascade review rows: {len(result.cascade.review)}")
    for name in (
        "materialized_transition_slices",
        "cascade_review",
        "execution_playbook",
        "tax_preflight_report",
        "additional_investment_plan",
        "monthly_sip_plan",
        "manifest",
    ):
        path = written.get(name)
        if path is not None:
            print(f"{name}: {path.relative_to(PROJECT_ROOT)}")
    print(format_redemption_summary(result.playbook))
    tax_path = written.get("tax_preflight_report")
    if tax_path is not None:
        print(tax_path.read_text(encoding="utf-8"), end="")
        print(
            "Cost basis is FIFO acquisition amount on lots the lock rules leave "
            "sellable. Section 112A grandfathering is not applied."
        )
    transition_manifest = _publish_transition_manifest(
        DEFAULT_TRANSITION_MANIFEST_PATH, inferred_as_of, TRANSITION_CONTRACT_VERSION, orders,
    )
    print(f"transition_manifest: {transition_manifest.relative_to(PROJECT_ROOT)}")
    print(f"LTS review manifest SHA-256: {sha256_file(written['manifest'])}")


if __name__ == "__main__":
    main()


__all__ = [
    "ACTIVE_ARTIFACTS",
    "DEFAULT_LTS_ROOT",
    "DEFAULT_POSITIONS_PATH",
    "LtsRunResult",
    "DEFAULT_TRANSITION_MANIFEST_PATH",
    "persist_lts_artifacts",
    "run_lts_transition",
    "write_transition_manifest",
]
