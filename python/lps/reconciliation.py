"""Reconcile many actual Transactions against each LTS economic order.

CAS owns physical units. The manifest records lineage and cumulative
observations, never creates or moves holdings. Human CLOSE declares execution
complete; monetary differences are visible and are not assumed to be taxes.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from hashlib import sha256
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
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
PARTIAL = "PARTIAL"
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
EXTENDED_MAPPING_FIELDS = (*MAPPING_FIELDS, "leg")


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
    partial: int = 0
    progress: tuple[dict, ...] = ()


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


def _valid_target_folio(order, folio):
    planned = str(order["target_folio"])
    return bool(folio) and not folio.startswith("NEW_FOLIO_") and (
        planned.startswith("NEW_FOLIO_") or planned == folio)


def _redemptions(order):
    return order.get("redemption_evidence", [])


def _purchases(order):
    return order.get("purchase_evidence", [])


def _redeemed_units(order):
    return sum((Decimal(e["allocated_units"]) for e in _redemptions(order)), Decimal(0))


def _remaining(order):
    return _order_units(order) - _redeemed_units(order)


def _verify_claims(orders, by_evidence, boundary):
    """Check stored lineage; a redemption may be shared only in conserved parts."""
    redeemed, purchased = defaultdict(Decimal), {}
    for order in orders:
        rs, ps = _redemptions(order), _purchases(order)
        if not isinstance(rs, list) or not isinstance(ps, list):
            raise ValueError("Legacy settlement has no cumulative evidence; human review required.")
        if order["status"] != PENDING and not rs:
            raise ValueError("Legacy settlement has no verifiable redemption evidence; human reconciliation required.")
        seen = set()
        for row in rs:
            ev = row["transaction"]
            rid = _evidence_id(ev)
            txs = by_evidence.get(rid, [])
            units = Decimal(row["allocated_units"])
            if (rid in seen or len(txs) != 1 or not _is_redemption(txs[0])
                    or not _same_source(order, txs[0]) or txs[0].transaction_date <= boundary
                    or not units.is_finite() or units <= 0):
                raise ValueError("Previously linked redemption evidence missing, ambiguous or inconsistent.")
            seen.add(rid)
            redeemed[rid] += units
        if _remaining(order) < 0:
            raise ValueError("Redeemed units exceed planned units.")
        earliest = min((r["transaction"]["date"] for r in rs), default=None)
        folios = set()
        for ev in ps:
            pid = _evidence_id(ev)
            txs = by_evidence.get(pid, [])
            if pid in purchased or len(txs) != 1 or not _is_purchase(txs[0]):
                raise ValueError("Previously linked purchase evidence missing, ambiguous or reused.")
            t = txs[0]
            if (t.investor != order["target_investor"] or t.isin != order["target_isin"]
                    or not _valid_target_folio(order, t.folio)
                    or earliest is None or ev["date"] < earliest
                    or t.amount is None or not t.amount.is_finite() or t.amount <= 0):
                raise ValueError("Previously linked purchase evidence disagrees with settlement.")
            folios.add(t.folio)
            purchased[pid] = order["order_id"]
        if len(folios) > 1:
            raise ValueError("One order must use one actual target folio.")
        if order["status"] == SETTLED and (_remaining(order) != 0 or not ps or not order["settled_at"]):
            raise ValueError("Closed order lacks complete verified physical execution.")
    for rid, units in redeemed.items():
        if units != -by_evidence[rid][0].units:
            raise ValueError("Previously linked redemption allocations do not conserve observed units.")
    return set(redeemed), purchased


def _mapping_rows(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) not in (MAPPING_FIELDS, EXTENDED_MAPPING_FIELDS):
            raise ValueError("Settlement mapping has an unexpected column layout.")
        rows = []
        seen = set()
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed settlement mapping row.")
            if not any(v.strip() for v in row.values()):
                continue
            row = {k: v.strip() for k, v in row.items()}
            row["leg"] = (row.get("leg") or "PURCHASE").upper()
            if row["leg"] not in ("REDEEM", "PURCHASE", "CLOSE"):
                raise ValueError("Settlement leg must be REDEEM, PURCHASE or CLOSE.")
            if row["leg"] == "CLOSE" and any(row[k] for k in MAPPING_FIELDS[1:]):
                raise ValueError("CLOSE row must contain only order_id and leg.")
            if row["leg"] != "CLOSE":
                units = Decimal(row["actual_units"])
                amount = Decimal(row["actual_amount"]) if row["actual_amount"] else None
                if (not units.is_finite() or units <= 0
                        or (amount is not None and (not amount.is_finite() or amount <= 0))
                        or (row["leg"] == "PURCHASE" and amount is None)):
                    raise ValueError("Invalid mapped units/amount.")
                row["actual_units"] = _decimal_text(units)
                row["actual_amount"] = _decimal_text(amount) or ""
                date.fromisoformat(row["settled_date"])
            key = tuple(row[k] for k in EXTENDED_MAPPING_FIELDS)
            if key in seen:
                raise ValueError("Duplicate settlement mapping row.")
            seen.add(key)
            rows.append(row)
        return rows


def _match_mapping(order, row, by_evidence):
    redemption = row["leg"] == "REDEEM"
    units = Decimal(row["actual_units"])
    amount = Decimal(row["actual_amount"]) if row["actual_amount"] else None
    matches = []
    for eid, txs in by_evidence.items():
        t = txs[0]
        if redemption:
            valid = _is_redemption(t) and _same_source(order, t) and -t.units == units
        else:
            valid = (_is_purchase(t) and t.investor == order["target_investor"]
                     and t.isin == order["target_isin"] and t.units == units)
        if (valid and t.folio == row["actual_folio"]
                and t.transaction_date.isoformat() == row["settled_date"]
                and (abs(t.amount) if t.amount is not None else None) == amount):
            matches.append(eid)
    if len(matches) != 1 or len(by_evidence[matches[0]]) != 1:
        return None
    return matches[0]


def _append_redemption(order, transaction, units):
    order.setdefault("redemption_evidence", []).append({
        "transaction": _evidence(transaction), "allocated_units": _decimal_text(units)})


def _progress(orders):
    # For a redemption spanning multiple orders, the recorded amount is
    # apportioned by units, not asserted as separate cash receipts.
    groups = defaultdict(list)
    for o in orders:
        for row in _redemptions(o):
            groups[_evidence_id(row["transaction"])].append((o["order_id"], row))
    amounts = defaultdict(Decimal)
    missing = set()
    allocated = set()
    for group in groups.values():
        group.sort(key=lambda item: item[0])
        ev = group[0][1]["transaction"]
        if ev["amount"] is None:
            missing.update(oid for oid, _ in group)
            continue
        amount = abs(Decimal(ev["amount"]))
        total_units = -Decimal(ev["units"])
        consumed = Decimal(0)
        cumulative_units = Decimal(0)
        quantum = Decimal(1).scaleb(min(-2, amount.as_tuple().exponent))
        for index, (oid, row) in enumerate(group):
            cumulative_units += Decimal(row["allocated_units"])
            cumulative_amount = (amount if index == len(group)-1 else
                (amount * cumulative_units / total_units).quantize(quantum, rounding=ROUND_HALF_EVEN))
            share = cumulative_amount - consumed
            amounts[oid] += share
            consumed += share
            if len(group) > 1:
                allocated.add(oid)
    result = []
    for o in orders:
        oid = o["order_id"]
        bought = sum((Decimal(e["units"]) for e in _purchases(o)), Decimal(0))
        paid = sum((Decimal(e["amount"]) for e in _purchases(o)), Decimal(0))
        proceeds = None if oid in missing else amounts[oid]
        result.append({
            "order_id": oid, "status": o["status"],
            "planned_units": _decimal_text(_order_units(o)),
            "redeemed_units": _decimal_text(_redeemed_units(o)),
            "remaining_units": _decimal_text(_remaining(o)),
            "purchased_units": _decimal_text(bought),
            "actual_target_folio": _purchases(o)[0]["folio"] if _purchases(o) else None,
            "recorded_redemption_amount": _decimal_text(proceeds),
            "redemption_amount_basis": "unavailable" if proceeds is None else
                ("allocated_by_units" if oid in allocated else "CAS_recorded_amount"),
            "recorded_purchase_amount": _decimal_text(paid),
            "recorded_amount_difference": _decimal_text(None if proceeds is None else proceeds-paid),
        })
    return tuple(result)


def reconcile(
    *, manifest_path: Path = DEFAULT_MANIFEST_PATH,
    transactions_path: Path = DEFAULT_TRANSACTIONS_PATH,
    positions_path: Path = DEFAULT_POSITIONS_PATH,
    settlement_mapping_path: Path | None = None,
    observation_as_of: date | None = None,
) -> ReconciliationResult:
    """Accumulate verified execution evidence and explicitly close orders."""
    if not manifest_path.is_file():
        return ReconciliationResult(manifest_present=False)
    sources = [manifest_path, transactions_path, positions_path]
    if settlement_mapping_path is not None and settlement_mapping_path.is_file():
        sources.append(settlement_mapping_path)
    hashes = {p: sha256_file(p) for p in sources}
    manifest = _load_manifest(manifest_path)
    original = json.dumps(manifest, sort_keys=True)
    boundary = date.fromisoformat(manifest["as_of"])
    if observation_as_of is not None and observation_as_of < boundary:
        raise ValueError("Observation date precedes the transition proposal.")
    orders = manifest["orders"]
    by_order = {o["order_id"]: o for o in orders}
    if len(by_order) != len(orders):
        raise ValueError("Duplicate transition order ID.")
    transactions = read_transactions(transactions_path)
    _validate_book(positions_path, transactions)
    if observation_as_of is not None and any(t.units and t.transaction_date > observation_as_of for t in transactions):
        raise ValueError("Transaction evidence extends beyond the observation date.")
    by_evidence = defaultdict(list)
    for t in transactions:
        if t.units:
            by_evidence[_evidence_id(_evidence(t))].append(t)
    used_redemptions, used_purchases = _verify_claims(orders, by_evidence, boundary)
    before_full = {o["order_id"] for o in orders if _remaining(o) == 0}
    rows = _mapping_rows(settlement_mapping_path) if settlement_mapping_path in sources else []
    if any(row["order_id"] not in by_order for row in rows):
        raise ValueError("Unknown order in settlement mapping.")
    issues, blocked = [], set()
    # Explicit redemption links resolve ambiguity before any automatic match.
    for row in rows:
        if row["leg"] != "REDEEM":
            continue
        oid = row["order_id"]
        order = by_order[oid]
        rid = _match_mapping(order, row, by_evidence)
        if rid is None:
            issues.append(f"{oid}: redemption evidence missing or ambiguous; mapping deferred.")
            blocked.add(oid)
            continue
        t = by_evidence[rid][0]
        if t.transaction_date <= boundary:
            raise ValueError("Mapped redemption predates the plan.")
        if rid in used_redemptions:
            if not any(_evidence_id(e["transaction"]) == rid and Decimal(e["allocated_units"]) == -t.units
                       for e in _redemptions(order)):
                raise ValueError("Redemption evidence already linked to another order or group.")
            continue
        if order["status"] == SETTLED or -t.units > _remaining(order):
            raise ValueError("Mapped redemption exceeds open order quantity.")
        _append_redemption(order, t, -t.units)
        used_redemptions.add(rid)
    # Auto-match all unclaimed tranches when the source has exactly one
    # open order. For several orders, only a full source-group redemption
    # is unambiguous under partial execution. No combinatorial guessing.
    groups = defaultdict(list)
    for o in orders:
        if _remaining(o) > 0:
            groups[(o["source_investor"], o["source_folio"], o["source_isin"])].append(o)
    for source, group in groups.items():
        candidates = [(rid, ts) for rid, ts in by_evidence.items()
                      if rid not in used_redemptions and _is_redemption(ts[0])
                      and ts[0].transaction_date > boundary
                      and (ts[0].investor, ts[0].folio, ts[0].isin) == source]
        if not candidates:
            continue
        candidates.sort(key=lambda item: (item[1][0].transaction_date, item[0]))
        quantity = sum((-ts[0].units for _, ts in candidates), Decimal(0))
        capacity = sum((_remaining(o) for o in group), Decimal(0))
        if any(len(ts) != 1 for _, ts in candidates) or any(o["order_id"] in blocked for o in group):
            issues.append(f"{'|'.join(source)}: ambiguous redemption evidence; explicit review required.")
            continue
        if len(group) == 1 and quantity <= capacity:
            for rid, ts in candidates:
                _append_redemption(group[0], ts[0], -ts[0].units)
                used_redemptions.add(rid)
        elif len(candidates) == 1 and quantity == capacity:
            rid, ts = candidates[0]
            for o in group:
                _append_redemption(o, ts[0], _remaining(o))
            used_redemptions.add(rid)
        else:
            issues.append(f"{'|'.join(source)}: multiple or excess redemption candidates; use REDEEM mapping rows.")
    # Reinvestment may begin after the first observed redemption, not after
    # all planned units have been sold. Explicit mapping supplies the lineage.
    for row in rows:
        if row["leg"] != "PURCHASE":
            continue
        oid = row["order_id"]
        o = by_order[oid]
        if not _valid_target_folio(o, row["actual_folio"]):
            raise ValueError(f"Invalid or unexpected actual folio for {oid}.")
        pid = _match_mapping(o, row, by_evidence)
        if pid is None:
            if o["status"] == SETTLED:
                raise ValueError(f"Cannot change an established settlement mapping for {oid}.")
            issues.append(f"{oid}: purchase evidence missing or ambiguous; mapping deferred.")
            blocked.add(oid)
            continue
        if pid in used_purchases:
            if used_purchases[pid] != oid:
                raise ValueError(f"Purchase evidence already linked to another order: {oid}.")
            continue
        if o["status"] == SETTLED:
            raise ValueError(f"Cannot add a purchase to closed order {oid}.")
        earliest = min((e["transaction"]["date"] for e in _redemptions(o)), default=None)
        t = by_evidence[pid][0]
        if earliest is None:
            issues.append(f"{oid}: redemption not yet verified; purchase mapping deferred.")
            blocked.add(oid)
            continue
        if t.transaction_date.isoformat() < earliest:
            raise ValueError(f"Purchase predates redemption for {oid}.")
        if any(e["folio"] != t.folio for e in _purchases(o)):
            raise ValueError(f"All purchase tranches for {oid} must use one actual folio.")
        o.setdefault("purchase_evidence", []).append(_evidence(t))
        used_purchases[pid] = oid
    closed_now = 0
    for o in orders:
        if o["status"] == SETTLED:
            continue
        if _remaining(o) == 0:
            o["status"] = FULFILLED
        elif _redemptions(o):
            o["status"] = PARTIAL
        else:
            o["status"] = PENDING
        o["settled_at"] = None
    for row in rows:
        if row["leg"] != "CLOSE":
            continue
        oid = row["order_id"]
        o = by_order[oid]
        if o["status"] == SETTLED:
            continue
        if oid in blocked or _remaining(o) != 0 or not _purchases(o):
            issues.append(f"{oid}: CLOSE deferred until all planned redemptions and mapped purchases are verified.")
            continue
        o["status"] = SETTLED
        o["settled_at"] = max([e["transaction"]["date"] for e in _redemptions(o)] + [e["date"] for e in _purchases(o)])
        closed_now += 1
    _verify_claims(orders, by_evidence, boundary)
    progress = _progress(orders)
    for o, summary in zip(orders, progress, strict=True):
        if _redemptions(o) or _purchases(o):
            o["execution_progress"] = summary
            if summary["recorded_amount_difference"] is None:
                issues.append(f"{o['order_id']}: recorded redemption amount unavailable.")
            elif Decimal(summary["recorded_amount_difference"]) != 0:
                issues.append(f"{o['order_id']}: recorded redemption less purchase amount = {summary['recorded_amount_difference']}; review difference (not verified net cash).")
    if any(sha256_file(p) != digest for p, digest in hashes.items()):
        raise ValueError("Reconciliation sources changed during observation.")
    if json.dumps(manifest, sort_keys=True) != original:
        manifest["settlement_evidence_version"] = 2
        _replace_json(manifest_path, manifest)
    statuses = [o["status"] for o in orders]
    return ReconciliationResult(
        manifest_present=True, as_of=manifest["as_of"], manifest_id=manifest["manifest_id"],
        order_count=len(orders), fulfilled_this_run=sum(_remaining(o)==0 and o["order_id"] not in before_full for o in orders),
        pending=statuses.count(PENDING), partial=statuses.count(PARTIAL),
        fulfilled=statuses.count(FULFILLED), settled=statuses.count(SETTLED),
        settled_this_run=closed_now, unresolved=tuple(issues), progress=progress,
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
    if status not in (PENDING, PARTIAL, FULFILLED, SETTLED):
        raise ValueError(f"Unsupported status {status!r}.")
    if status == SETTLED:
        if not isinstance(settled_at, str) or not settled_at.strip():
            raise ValueError("Closed order requires settled_at.")
        date.fromisoformat(settled_at)
    elif settled_at is not None and status != FULFILLED:
        raise ValueError("Open order cannot have settled_at.")


def _replace_json(path: Path, payload: dict[str, object]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


__all__ = [
    "DEFAULT_MANIFEST_PATH", "DEFAULT_POSITIONS_PATH", "DEFAULT_TRANSACTIONS_PATH",
    "MAPPING_FIELDS", "ORDER_FIELDS", "SETTLED", "ReconciliationResult", "reconcile",
]
