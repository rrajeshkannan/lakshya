"""Import and validate a full-history CAS into the LPS factual book."""

from __future__ import annotations

import argparse
import getpass
import tempfile
from shutil import rmtree
from datetime import date
from pathlib import Path

from core.operator_output import display_path, outcome, run_cli
from .adapter import adapt_cas
from .validation import (
    validate_parse_warnings, validate_reconstructed_balances, validate_scheme_unit_balances,
)
from .slice_preservation import preserve_investor_slices, SharedAttributionRequired
from lps.attribution_review import read_allocations, purpose_names, write_review
from lps.position_persistence import read_positions, write_positions
from lps.positions import physical_position_totals, physical_transaction_totals
from lps.transaction_persistence import read_transactions, write_transactions
from lps.transactions import Transaction

PROJECT_ROOT = Path(__file__).resolve().parents[3]
INPUT_DIR = PROJECT_ROOT / "input"
LPS_DATA_DIR = PROJECT_ROOT / "data" / "lps"
TRANSACTIONS_PATH = LPS_DATA_DIR / "transactions.csv"
POSITIONS_PATH = LPS_DATA_DIR / "positions.csv"


def _load_casparser():
    try:
        import casparser
    except ImportError as exc:
        raise SystemExit(
            "casparser is not installed. Install/update it with:\n"
            "  python -m pip install -U casparser"
        ) from exc
    return casparser


def _replace_investor_transactions(
    existing: list[Transaction], investor: str, incoming: list[Transaction]
) -> list[Transaction]:
    # A full-history CAS replaces this investor's ledger. Appending would double-count historical units.
    retained = [transaction for transaction in existing if transaction.investor != investor]
    return retained + incoming


def persist_investor_observation(
    investor: str, incoming: list[Transaction], *,
    transactions_path: Path, positions_path: Path,
    allocations=None, purposes=None, closing_balances=None,
) -> tuple[int, list[tuple[str, str, str]]]:
    """Validate the complete replacement before writing either factual file.

    The two replacements are individually atomic. Exclusive operator access
    and a private backup are required; pair-wide crash recovery is not yet
    guaranteed.
    The PDF runner supplies printed closing balances; callers supplying
    already-normalized evidence may not have a source statement.
    """
    if closing_balances is not None:
        validate_reconstructed_balances(closing_balances, physical_transaction_totals(incoming))
    existing_transactions = read_transactions(transactions_path) if transactions_path.exists() else []
    existing_positions = read_positions(positions_path) if positions_path.exists() else []
    family_positions, unassigned = preserve_investor_slices(
        existing_positions, investor, existing_transactions, incoming,
        allocations=allocations, purposes=purposes,
    )
    if closing_balances is not None:
        validate_reconstructed_balances(
            closing_balances,
            physical_position_totals(p for p in family_positions if p.id.investor == investor),
        )
    family_transactions = _replace_investor_transactions(existing_transactions, investor, incoming)
    transactions_path.parent.mkdir(parents=True, exist_ok=True)
    positions_path.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".cas-", dir=transactions_path.parent))
    try:
        write_transactions(work / "transactions.csv", family_transactions)
        write_positions(work / "positions.csv", family_positions)
        (work / "transactions.csv").replace(transactions_path)
        (work / "positions.csv").replace(positions_path)
    finally:
        rmtree(work)
    return sum(p.id.investor == investor and p.units != 0 for p in family_positions), unassigned


def run(
    pdf_path: Path,
    password: str,
    investor: str | None = None,
    valuation_as_of_date: date | None = None,
    attribution_path: Path | None = None,
    review_path: Path | None = None,
) -> None:
    casparser = _load_casparser()

    print(f"Reading: {pdf_path.relative_to(PROJECT_ROOT)}")
    data = casparser.read_cas_pdf(str(pdf_path), password)

    print("Validating parser warnings ...")
    validate_parse_warnings(data)

    print("Reconciling scheme unit balances ...")
    ledger_investor = investor or str(data.investor_info.name).strip()
    # Use the statement's closing units as independent evidence for both reconstructed ledgers.
    closing_balances = validate_scheme_unit_balances(data, investor=ledger_investor)
    print(f"Validated {len(closing_balances)} full-history scheme block(s).")

    transactions = adapt_cas(data, investor_override=investor)
    print(f"Adapted {len(transactions)} transaction(s) for {ledger_investor}.")

    if valuation_as_of_date is not None and any(
        transaction.transaction_date > valuation_as_of_date for transaction in transactions
    ):
        raise ValueError("CAS contains transactions after the declared observation boundary.")
    try:
        active_count, unassigned = persist_investor_observation(
            ledger_investor, transactions, transactions_path=TRANSACTIONS_PATH,
            positions_path=POSITIONS_PATH,
            closing_balances=closing_balances,
            allocations=read_allocations(attribution_path) if attribution_path else None,
            purposes=purpose_names(LPS_DATA_DIR.parent / "lfs" / "purpose.csv") if attribution_path else None,
        )
    except SharedAttributionRequired as exc:
        for holding, (_, total) in exc.reviews.items():
            print("Required observed total: " + "|".join(holding) + f" = {total} units")
        if review_path:
            write_review(review_path, [row for rows, _ in exc.reviews.values() for row in rows])
            print(f"Review template: {review_path}")
        raise
    print(f"Active accepted/observed slices: {active_count}")
    if valuation_as_of_date is not None:
        print(f"Observation boundary: {valuation_as_of_date.isoformat()} (NAV valuation deferred).")
    attention = ["Human attribution required for observed holding: " + "|".join(key)
                 for key in unassigned]
    boundary = valuation_as_of_date.isoformat() if valuation_as_of_date else "YYYY-MM-DD"
    outcome(f"CAS import PASS for {ledger_investor}: validated units and persisted factual evidence.",
            attention=attention,
            inspect=[display_path(TRANSACTIONS_PATH, PROJECT_ROOT),
                     display_path(POSITIONS_PATH, PROJECT_ROOT)],
            next_step="Import the other investor's CAS if not yet done. After both pass, "
                      f"value holdings and reconcile attribution:\n  python -m lps.runner --as-of {boundary}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="CAS PDF path; relative paths are resolved from repo root")
    parser.add_argument("--investor", help="Lakshya investor label, e.g. Amma or Appanna")
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="statement observation date (YYYY-MM-DD); pricing is done by lps.runner",
    )
    parser.add_argument("--attribution", type=Path, help="Accept exact reviewed Slice allocation for changed shared holdings.")
    parser.add_argument("--review-output", type=Path, help="Write a local editable review only if shared attribution is ambiguous.")
    args = parser.parse_args()

    pdf_path = args.pdf if args.pdf.is_absolute() else PROJECT_ROOT / args.pdf
    pdf_path = pdf_path.resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"CAS PDF not found: {pdf_path}")
    if not pdf_path.is_relative_to(INPUT_DIR.resolve()):
        raise ValueError("For safety, CAS input must be stored under the repository input/ directory.")

    password = getpass.getpass("CAS password: ")
    run(
        pdf_path,
        password,
        investor=args.investor,
        valuation_as_of_date=args.as_of,
        attribution_path=args.attribution, review_path=args.review_output,
    )


if __name__ == "__main__":
    run_cli(main, root=PROJECT_ROOT, runner="cas_import",
            next_step="Resolve the import issue using Step 2 of the annual runbook; retry before valuation.")
