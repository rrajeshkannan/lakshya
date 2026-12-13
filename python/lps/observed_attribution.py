"""Accept observed attribution without inventing units or rewriting history.

Verified purchase lineage supplies the Purpose on the normal path. Where
the entire holding is not explained by one intended Slice/Purpose, require
an explicit full-holding allocation. Existing accepted attribution is never
silently overwritten by an old order.
"""
from __future__ import annotations

import json
import tempfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from shutil import rmtree

from core.hashing import sha256_file
from .attribution_review import accepted_allocation, key, observation_digest, purpose_names, read_allocations, review_rows, write_review
from .positions import Position, PositionId, validate_physical_book
from .position_persistence import read_positions, write_positions
from .transaction_persistence import read_transactions
from .reconciliation import _load_manifest, _verify_claims
from .transactions import transaction_evidence as _evidence, transaction_evidence_id as _evidence_id
from .attribution_promotion import _replace_positions

ZERO = Decimal(0)


def _nav(group):
    active = [p for p in group if p.units]
    values = {p.nav for p in active}
    if len(values) != 1 or None in values:
        raise ValueError("Run LPS valuation before accepting observed attribution.")
    nav = next(iter(values))
    if not nav.is_finite() or nav <= ZERO or any(p.market_value != p.units * nav for p in active):
        raise ValueError("Invalid observed valuation.")
    return nav


def _commit(data_root, path, positions, sources, *, as_of, reviewed):
    """Archive accepted before/after books privately, then replace atomically."""
    root = data_root / "lps" / "attribution_acceptances" / "observed"
    root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".accept-", dir=root))
    try:
        (tmp / "positions_before.csv").write_bytes(path.read_bytes())
        write_positions(tmp / "positions_after.csv", positions)
        before = sha256_file(tmp / "positions_before.csv")
        after = sha256_file(tmp / "positions_after.csv")
        if before != sources[path] or any(sha256_file(p) != h for p, h in sources.items()):
            raise ValueError("Attribution sources changed; regenerate review.")
        receipt = {"as_of": as_of.isoformat(), "before_sha256": before,
                   "after_sha256": after, "reviewed_holdings": reviewed,
                   "sources": {str(p.relative_to(data_root)) if p.is_relative_to(data_root) else p.name: h
                               for p, h in sources.items()}}
        (tmp / "acceptance.json").write_text(json.dumps(receipt, indent=2) + "\n")
        # Keep evidence-bound history without overwriting an earlier acceptance.
        archive = root / (before + "-" + after + "-" + sources[data_root / "lps" / "transactions.csv"])
        if archive.exists():
            if (sha256_file(archive / "positions_before.csv") != before
                    or sha256_file(archive / "positions_after.csv") != after):
                raise ValueError("Observed attribution archive mismatch.")
        else:
            tmp.rename(archive)
        _replace_positions(path, archive / "positions_after.csv")
    finally:
        if tmp.exists():
            rmtree(tmp)


def reconcile_attribution(*, data_root: Path, as_of: date,
                          review_path: Path | None = None,
                          allocation_path: Path | None = None,
                          review_holdings=()):
    """Promote only fully explained unassigned purchases; expose exceptions.

    A purchase mapping is the human's acceptance of the order's intended
    Purpose. A full-holding manual allocation is an explicit override.
    No cash or transaction mutation; manual rows bind current evidence.
    """
    lps = data_root / "lps"
    book, ledger, intent, manifest = (lps / "positions.csv", lps / "transactions.csv",
                                     data_root / "lfs" / "purpose.csv", lps / "transition_manifest.json")
    paths = [book, ledger, intent]
    if manifest.is_file():
        paths.append(manifest)
    if allocation_path:
        paths.append(allocation_path)
    sources = {p: sha256_file(p) for p in paths}
    positions, transactions = read_positions(book), read_transactions(ledger)
    validate_physical_book(positions, transactions)
    if any(t.units and t.transaction_date > as_of for t in transactions):
        raise ValueError("Transaction evidence extends beyond observation date.")
    purposes = purpose_names(intent)
    groups = defaultdict(list)
    for p in positions:
        groups[key(p)].append(p)
    events = defaultdict(list)
    evidence = defaultdict(list)
    for t in transactions:
        if t.units:
            events[key(t)].append(t)
            evidence[_evidence_id(_evidence(t))].append(t)
    targets = defaultdict(list)
    source_orders = defaultdict(list)
    if manifest.is_file():
        document = _load_manifest(manifest)
        orders = document["orders"]
        if len({o["order_id"] for o in orders}) != len(orders):
            raise ValueError("Duplicate order ID.")
        boundary = date.fromisoformat(document["as_of"])
        _verify_claims(orders, evidence, boundary)
        for o in orders:
            source_orders[(o["source_investor"], o["source_folio"], o["source_isin"])].append(o)
            for ev in o.get("purchase_evidence", []):
                targets[(ev["investor"], ev["folio"], ev["isin"])].append((o, ev))
    # A previous explicit acceptance of this exact allocation and unit evidence
    # remains valid through repricing, but not new physical events.
    accepted = set()
    archive_root = lps / "attribution_acceptances" / "observed"
    for receipt_path in archive_root.glob("*/acceptance.json"):
        receipt = json.loads(receipt_path.read_text())
        if sha256_file(receipt_path.parent / "positions_after.csv") != receipt["after_sha256"]:
            raise ValueError("Observed attribution archive provenance mismatch.")
        accepted.update(receipt.get("reviewed_holdings", []))
    manual = read_allocations(allocation_path) if allocation_path else {}
    requested = set(review_holdings)
    if set(manual) - set(groups) or requested - set(groups):
        raise ValueError("Attribution review names an unobserved holding.")
    replacements, exceptions, promoted = {}, {}, []
    for holding, group in sorted(groups.items()):
        active = [p for p in group if p.units]
        if not active:
            if holding in manual or holding in requested:
                raise ValueError("Cannot attribute an inactive holding.")
            continue
        if holding in manual:
            replacements[holding] = accepted_allocation(holding, manual[holding], group, transactions,
                                                        purposes, nav=_nav(group))
            promoted.append(holding)
            continue
        claims = targets.get(holding, [])
        claim_intents = {(o["purpose"], o["target_slice"]) for o, _ in claims}
        expected_ids = {_evidence_id(ev) for _, ev in claims}
        actual_ids = {_evidence_id(_evidence(t)) for t in events[holding]}
        total = sum((p.units for p in active), ZERO)
        claimed = sum((Decimal(ev["units"]) for _, ev in claims), ZERO)
        unassigned = any(not p.purpose for p in active)
        # Do not automatically reinterpret an existing accepted allocation.
        # Normal newly created dedicated folios have only linked purchases.
        if (holding not in requested and unassigned and all(not p.purpose for p in active)
                and len(claim_intents) == 1 and expected_ids == actual_ids and claimed == total
                and len(events[holding]) == len(claims)):
            purpose, slice_name = next(iter(claim_intents))
            if purpose in purposes and slice_name.startswith("slice-") and slice_name[6:].isdigit() and int(slice_name[6:]) >= 1:
                nav = _nav(group)
                replacements[holding] = [Position(PositionId(*holding, slice_name), total, nav, total*nav, purpose)]
                promoted.append(holding)
                continue
        conflicting = bool(claims) and (unassigned or {p.purpose for p in active} != {o["purpose"] for o, _ in claims})
        unknown = any(p.purpose not in purposes for p in active)
        # A residual source can require the accepted annual re-slicing even
        # when its physical total is already correct. Do not guess allocation.
        residual = any(o.get("redemption_evidence") for o in source_orders.get(holding, []))
        already_accepted = observation_digest(holding, group, transactions) in accepted
        if holding in requested or unknown or ((conflicting or residual) and not already_accepted):
            reason = ("explicit review" if holding in requested else
                      "unassigned or closed Purpose" if unknown else
                      "purchase attribution conflict" if conflicting else "review residual source allocation")
            exceptions[holding] = reason
    after = [p for p in positions if key(p) not in replacements]
    after.extend(p for group in replacements.values() for p in group)
    if review_path and exceptions and review_path.exists():
        raise ValueError("Review file already exists; preserve or move it before generating.")
    if replacements:
        after.sort(key=lambda p: p.id.key)
        reviewed = [observation_digest(h, after, transactions) for h in replacements]
        _commit(data_root, book, after, sources, as_of=as_of, reviewed=reviewed)
    if review_path and exceptions:
        current = after if replacements else positions
        rows = [row for holding in exceptions for row in review_rows(holding, current, transactions)[0]]
        write_review(review_path, rows)
    return {"promoted": [list(h) for h in promoted],
            "exceptions": [{"holding": list(h), "reason": reason} for h, reason in exceptions.items()]}
