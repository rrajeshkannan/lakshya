"""Reconcile transition orders against observed CAS evidence, never move units.

FULFILLED means redemption observed. SETTLED means a human-linked purchase
also observed. Neither status establishes Purpose attribution or writes
Positions/Transactions. CAS is the only source of physical movements.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from core.hashing import sha256_file
from .position_persistence import read_positions
from .transaction_persistence import read_transactions
from .transactions import Transaction


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "lps" / "transition_manifest.json"
DEFAULT_TRANSACTIONS_PATH = PROJECT_ROOT / "data" / "lps" / "transactions.csv"
DEFAULT_POSITIONS_PATH = PROJECT_ROOT / "data" / "lps" / "positions.csv"

ORDER_FIELDS = (
    "order_id",
    "source_investor",
    "source_folio",
    "source_isin",
    "units_to_redeem",
    "target_investor",
    "target_folio",
    "target_isin",
    "target_slice",
    "purpose",
    "status",
    "settled_at",
)
PENDING = "PENDING"
FULFILLED = "FULFILLED"
SETTLED = "SETTLED"
REDEMPTION = "Redemption"
MAPPING_FIELDS = (
    "order_id",
    "actual_folio",
    "actual_units",
    "actual_amount",
    "settled_date",
)


@dataclass(frozen=True)
class ReconciliationResult:
    """Outcome of one reconciliation pass."""

    manifest_present: bool
    as_of: str | None = None
    manifest_id: str | None = None
    order_count: int = 0
    fulfilled_this_run: int = 0
    pending: int = 0
    fulfilled: int = 0
    settled: int = 0
    positions_changed: bool = False
    settled_this_run: int = 0
    unresolved: tuple[str, ...] = ()


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if not value.is_finite():
        raise ValueError("Non-finite Transaction evidence.")
    raw = format(value, "f")
    return raw.rstrip("0").rstrip(".") if "." in raw and value else (raw if value else "0")


def _evidence(transaction: Transaction) -> dict:
    return {
        "date": transaction.transaction_date.isoformat(),
        "event_type": transaction.event_type,
        "investor": transaction.investor,
        "folio": transaction.folio,
        "isin": transaction.isin,
        "units": _decimal_text(transaction.units),
        "amount": _decimal_text(transaction.amount),
        "price": _decimal_text(transaction.price),
        "description": transaction.source_description,
    }


def _evidence_id(evidence: dict) -> str:
    return sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode()).hexdigest()


def _same_source(order, transaction):
    return (transaction.investor, transaction.folio, transaction.isin) == (
        order["source_investor"], order["source_folio"], order["source_isin"])


def _order_units(order):
    return Decimal(order["units_to_redeem"])


def _is_redemption(t):
    return t.event_type.strip() == "Redemption" and t.units is not None and t.units < 0


def _is_purchase(t):
    # SIP, dividend reinvestment and switches are not assumed to be a
    # cash reinvestment of this order.
    return t.event_type.strip() == "Purchase" and t.units is not None and t.units > 0


def _validate_book(positions_path, transactions):
    positions = read_positions(positions_path)
    if len({p.id.key for p in positions}) != len(positions):
        raise ValueError("Duplicate established Position identity.")
    actual, observed = defaultdict(Decimal), defaultdict(Decimal)
    for p in positions:
        if not p.units.is_finite() or p.units < 0:
            raise ValueError("Invalid established units.")
        actual[(p.id.investor, p.id.folio, p.id.isin)] += p.units
    for t in transactions:
        if t.units is not None:
            if not t.units.is_finite():
                raise ValueError("Invalid observed Transaction units.")
            observed[(t.investor, t.folio, t.isin)] += t.units
    if {k: v for k, v in actual.items() if v} != {k: v for k, v in observed.items() if v}:
        raise ValueError("Position units disagree with the CAS Transaction ledger; resolve import first.")


def _unique_subset(orders, units):
    """Return all possible matches (or None when bounded search is unsafe)."""
    if not orders:
        return []
    if len(orders) > 16:
        if sum(map(_order_units, orders), Decimal(0)) == units:
            return [tuple(o["order_id"] for o in orders)]
        return None
    matches = []
    for size in range(1, len(orders) + 1):
        for subset in combinations(orders, size):
            if sum(map(_order_units, subset), Decimal(0)) == units:
                matches.append(tuple(o["order_id"] for o in subset))
    return matches


def _verify_claims(orders, by_evidence, boundary):
    """Revalidate all previously linked events; no evidence can be replayed."""
    redemption_groups = defaultdict(list)
    purchase_ids = set()
    for order in orders:
        status = order["status"]
        redemption = order.get("redemption_evidence")
        purchase = order.get("purchase_evidence")
        if status == PENDING:
            if redemption or purchase:
                raise ValueError("Pending order contains settlement evidence.")
            continue
        if not isinstance(redemption, dict):
            raise ValueError("Legacy settlement has no verifiable redemption evidence; human reconciliation required.")
        rid = _evidence_id(redemption)
        txs = by_evidence.get(rid, [])
        if len(txs) != 1 or not _is_redemption(txs[0]) or not _same_source(order, txs[0]) or txs[0].transaction_date <= boundary:
            raise ValueError("Previously linked redemption evidence missing, ambiguous or inconsistent.")
        redemption_groups[rid].append(order)
        if status == FULFILLED:
            if purchase or order["settled_at"] != redemption["date"]:
                raise ValueError("Invalid redemption-observed state.")
            continue
        if not isinstance(purchase, dict):
            raise ValueError("Legacy settlement has no verifiable purchase evidence; human reconciliation required.")
        pid = _evidence_id(purchase)
        candidates = by_evidence.get(pid, [])
        if len(candidates) != 1 or pid in purchase_ids or not _is_purchase(candidates[0]):
            raise ValueError("Previously linked purchase evidence missing, ambiguous or reused.")
        t = candidates[0]
        if (t.investor != order["target_investor"] or t.isin != order["target_isin"]
            or t.folio != order.get("actual_folio") or t.transaction_date.isoformat() != order["settled_at"]
            or t.transaction_date.isoformat() < redemption["date"]
            or t.units != Decimal(order["settled_units"]) or t.amount is None
            or t.amount != Decimal(order["settled_amount"]) or t.amount <= 0):
            raise ValueError("Previously linked purchase evidence disagrees with settlement.")
        if not _valid_target_folio(order, t.folio):
            raise ValueError("Previously linked purchase has an unexpected folio.")
        purchase_ids.add(pid)
    for rid, group in redemption_groups.items():
        if sum(map(_order_units, group), Decimal(0)) != -by_evidence[rid][0].units:
            raise ValueError("Previously linked redemption group does not conserve observed units.")
    return set(redemption_groups), purchase_ids


def _valid_target_folio(order, folio):
    planned = str(order["target_folio"])
    return bool(folio) and not folio.startswith("NEW_FOLIO_") and (
        planned.startswith("NEW_FOLIO_") or planned == folio)


def _mapping_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != MAPPING_FIELDS:
            raise ValueError("Settlement mapping has an unexpected column layout.")
        rows = []
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed settlement mapping row.")
            if any(v.strip() for v in row.values()):
                rows.append({k: v.strip() for k, v in row.items()})
    return rows


def reconcile(
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    transactions_path: Path = DEFAULT_TRANSACTIONS_PATH,
    positions_path: Path = DEFAULT_POSITIONS_PATH,
    settlement_mapping_path: Path | None = None,
    observation_as_of: date | None = None,
) -> ReconciliationResult:
    """Record uniquely matched redemptions and verified mapped purchases.

    Match only post-plan evidence. Competing matches and duplicate identical
    events stay unresolved. Existing claims are verified before any write.
    The complete manifest replacement is atomic; no financial book mutation.
    """
    if not manifest_path.is_file():
        return ReconciliationResult(manifest_present=False)
    sources = [manifest_path, transactions_path, positions_path]
    if settlement_mapping_path is not None and settlement_mapping_path.is_file():
        sources.append(settlement_mapping_path)
    hashes = {p: sha256_file(p) for p in sources}
    manifest = _load_manifest(manifest_path)
    boundary = date.fromisoformat(manifest["as_of"])
    if observation_as_of is not None and observation_as_of < boundary:
        raise ValueError("Observation date precedes the transition proposal.")
    orders = manifest["orders"]
    by_order = {o["order_id"]: o for o in orders}
    if len(by_order) != len(orders):
        raise ValueError("Duplicate transition order ID.")
    transactions = read_transactions(transactions_path)
    if observation_as_of is not None and any(t.units and t.transaction_date > observation_as_of for t in transactions):
        raise ValueError("Transaction evidence extends beyond the observation date.")
    _validate_book(positions_path, transactions)
    by_evidence = defaultdict(list)
    for t in transactions:
        if t.units:
            by_evidence[_evidence_id(_evidence(t))].append(t)
    used_redemptions, used_purchases = _verify_claims(orders, by_evidence, boundary)

    # All candidates are considered before marking any order. A competing
    # event or subset must not become "unique" merely because of iteration order.
    candidates = {}
    contested = Counter()
    issues = []
    for rid, txs in sorted(by_evidence.items()):
        t = txs[0]
        if rid in used_redemptions or t.transaction_date <= boundary or not _is_redemption(t):
            continue
        pending = [o for o in orders if o["status"] == PENDING and _same_source(o, t)]
        if not pending:
            continue
        matches = _unique_subset(pending, -t.units)
        if matches is None:
            contested.update(o["order_id"] for o in pending)
            issues.append("Redemption matching limit exceeded; human review required.")
            continue
        implicated = set(i for group in matches for i in group)
        contested.update(implicated)
        if len(txs) != 1 or len(matches) != 1:
            issues.append(f"Unresolved redemption evidence {rid}: ambiguous or no exact order group.")
            continue
        candidates[rid] = matches[0]
    redeemed = 0
    for rid, group in candidates.items():
        if any(contested[i] != 1 for i in group):
            issues.append(f"Competing redemption evidence {rid}; human review required.")
            continue
        evidence = _evidence(by_evidence[rid][0])
        for i in group:
            order = by_order[i]
            order["status"] = FULFILLED
            order["settled_at"] = evidence["date"]
            order["redemption_evidence"] = evidence
            redeemed += 1

    # Human mapping links an actual purchase to a specific redemption order.
    # It is a claim, not source evidence. One purchase row per order for now.
    settled_now = 0
    seen = set()
    if settlement_mapping_path is not None and settlement_mapping_path.is_file():
        for row in _mapping_rows(settlement_mapping_path):
            oid = row["order_id"]
            if oid in seen or oid not in by_order:
                raise ValueError("Duplicate or unknown order in settlement mapping.")
            seen.add(oid)
            order = by_order[oid]
            folio = row["actual_folio"]
            units, amount = Decimal(row["actual_units"]), Decimal(row["actual_amount"])
            day = date.fromisoformat(row["settled_date"])
            if not units.is_finite() or units <= 0 or not amount.is_finite() or amount <= 0:
                raise ValueError(f"Invalid mapped units/amount for {oid}.")
            if not _valid_target_folio(order, folio):
                raise ValueError(f"Invalid or unexpected actual folio for {oid}.")
            if order["status"] == PENDING:
                issues.append(f"{oid}: redemption not yet verified; purchase mapping deferred.")
                continue
            if day.isoformat() < order["redemption_evidence"]["date"]:
                raise ValueError(f"Purchase predates redemption for {oid}.")
            matches = [(pid, ts[0]) for pid, ts in by_evidence.items()
                       if _is_purchase(ts[0]) and ts[0].investor == order["target_investor"]
                       and ts[0].isin == order["target_isin"] and ts[0].folio == folio
                       and ts[0].transaction_date == day and ts[0].units == units and ts[0].amount == amount]
            if order["status"] == SETTLED:
                if (order.get("actual_folio") != folio or order["settled_at"] != day.isoformat()
                    or Decimal(order["settled_units"]) != units or Decimal(order["settled_amount"]) != amount):
                    raise ValueError(f"Cannot change an established settlement mapping for {oid}.")
                continue
            if len(matches) != 1 or len(by_evidence[matches[0][0]]) != 1:
                issues.append(f"{oid}: purchase evidence missing or ambiguous; mapping deferred.")
                continue
            pid, t = matches[0]
            if pid in used_purchases:
                raise ValueError(f"Purchase evidence already linked to another order: {oid}.")
            used_purchases.add(pid)
            order["status"] = SETTLED
            order["actual_folio"] = folio
            order["settled_at"] = day.isoformat()
            order["settled_units"] = format(units, "f")
            order["settled_amount"] = format(amount, "f")
            order["purchase_evidence"] = _evidence(t)
            settled_now += 1

    _verify_claims(orders, by_evidence, boundary)
    if any(sha256_file(p) != digest for p, digest in hashes.items()):
        raise ValueError("Reconciliation sources changed during observation.")
    if redeemed or settled_now:
        manifest["settlement_evidence_version"] = 1
        _replace_json(manifest_path, manifest)
    statuses = [o["status"] for o in orders]
    return ReconciliationResult(
        manifest_present=True, as_of=manifest["as_of"], manifest_id=manifest["manifest_id"],
        order_count=len(orders), fulfilled_this_run=redeemed, pending=statuses.count(PENDING),
        fulfilled=statuses.count(FULFILLED), settled=statuses.count(SETTLED),
        settled_this_run=settled_now, unresolved=tuple(issues),
    )


def _load_manifest(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Transition manifest must be an object: {path}")
    as_of = payload.get("as_of")
    manifest_id = payload.get("manifest_id")
    if not isinstance(as_of, str) or not as_of.strip():
        raise ValueError(f"Transition manifest as_of must be a date string: {path}")
    date.fromisoformat(as_of)
    if not isinstance(manifest_id, str) or not manifest_id.strip():
        raise ValueError(f"Transition manifest manifest_id is required: {path}")
    contract_version = payload.get("contract_version")
    if isinstance(contract_version, bool) or not isinstance(contract_version, int):
        raise ValueError(f"Transition manifest contract_version must be an integer: {path}")
    orders = payload.get("orders")
    if not isinstance(orders, list):
        raise ValueError(f"Transition manifest orders must be a list: {path}")
    for index, order in enumerate(orders, start=1):
        _validate_order(order, index, path)
    return payload


def _validate_order(order: object, index: int, path: Path) -> None:
    if not isinstance(order, dict):
        raise ValueError(f"Transition order {index} in {path} must be an object.")
    missing = [field for field in ORDER_FIELDS if field not in order]
    if missing:
        raise ValueError(
            f"Transition order {index} in {path} is missing fields: {', '.join(missing)}"
        )
    units = order["units_to_redeem"]
    if not isinstance(units, str) or not units.strip():
        raise ValueError(
            f"Transition order {index} units_to_redeem must be a decimal string."
        )
    quantity = Decimal(units)
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError(f"Transition order {index} units_to_redeem must be positive.")
    status = order["status"]
    settled_at = order["settled_at"]
    if status == PENDING:
        if settled_at is not None:
            raise ValueError(f"Pending transition order {index} cannot have settled_at.")
        return
    if status == FULFILLED:
        if not isinstance(settled_at, str) or not settled_at.strip():
            raise ValueError(f"Fulfilled transition order {index} requires settled_at.")
        date.fromisoformat(settled_at)
        return
    if status == SETTLED:
        if not isinstance(settled_at, str) or not settled_at.strip():
            raise ValueError(f"Settled transition order {index} requires settled_at.")
        date.fromisoformat(settled_at)
        for field in ("settled_units", "settled_amount"):
            raw = order.get(field)
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError(f"Settled transition order {index} requires {field}.")
            Decimal(raw)
        folio = order.get("target_folio")
        if not isinstance(folio, str) or not folio.strip():
            raise ValueError(f"Settled transition order {index} requires target_folio.")
        return
    raise ValueError(f"Transition order {index} has unsupported status {status!r}.")


def _replace_json(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


__all__ = [
    "DEFAULT_MANIFEST_PATH", "DEFAULT_POSITIONS_PATH", "DEFAULT_TRANSACTIONS_PATH",
    "MAPPING_FIELDS", "ORDER_FIELDS", "SETTLED", "ReconciliationResult", "reconcile",
]
