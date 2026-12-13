"""Preserve accepted Purpose attribution across full-history CAS observations."""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from typing import Sequence

from lps.positions import Position, PositionId, reconstruct_positions
from lps.attribution_review import accepted_allocation, review_rows
from lps.transactions import Transaction


def physical_key(value: Position | Transaction) -> tuple[str, str, str]:
    identity = value.id if isinstance(value, Position) else value
    return identity.investor, identity.folio, identity.isin


def _unit_events(transactions: Sequence[Transaction]) -> dict:
    """Compare unit-bearing evidence as multisets, not just net units."""
    events = defaultdict(Counter)
    for transaction in transactions:
        if transaction.units is None or transaction.units == 0:
            continue
        if not transaction.units.is_finite():
            raise ValueError("Non-finite units in CAS transaction evidence.")
        events[physical_key(transaction)][transaction] += 1
    return events


class SharedAttributionRequired(ValueError):
    def __init__(self, reviews):
        self.reviews = reviews
        super().__init__("Human reconciliation required for changed shared holdings; CAS replacement has not been applied: " + "; ".join("|".join(key) for key in reviews))


def preserve_investor_slices(
    existing: Sequence[Position], investor: str,
    prior_transactions: Sequence[Transaction], incoming_transactions: Sequence[Transaction],
    *, allocations=None, purposes=None,
) -> tuple[list[Position], list[tuple[str, str, str]]]:
    """Reconstruct factual totals and carry only unambiguous attribution.

    Unchanged multi-Slice holdings retain every established identity and unit
    allocation. Changed shared holdings require human reconciliation, except
    complete liquidation (all slices necessarily become zero). A sole existing
    Slice keeps its accepted Purpose. New holdings have unassigned primary
    slices, not a guessed Purpose. No files are modified here.
    """
    if any(t.investor != investor for t in incoming_transactions):
        raise ValueError("CAS contains unexpected Investor identity.")
    prior = [t for t in prior_transactions if t.investor == investor]
    old = [p for p in existing if p.id.investor == investor]
    if len({p.id.key for p in old}) != len(old):
        raise ValueError("Duplicate existing Position identity.")
    if any(not p.units.is_finite() or p.units < 0 for p in old):
        raise ValueError("Invalid existing Position units.")
    groups = defaultdict(list)
    for p in old:
        groups[physical_key(p)].append(p)
    prior_events, incoming_events = _unit_events(prior), _unit_events(incoming_transactions)
    # Full-history imports must not silently omit previously observed
    # unit-bearing evidence (including duplicate identical rows).
    for key, counts in prior_events.items():
        if counts - incoming_events.get(key, Counter()):
            raise ValueError(f"CAS omits or revises prior unit-bearing evidence for {key}; reconcile the source history first.")
    observed = {physical_key(p): p for p in reconstruct_positions(list(incoming_transactions))}
    before = {physical_key(p): p.units for p in reconstruct_positions(prior) if p.units}
    if before != {key: sum((p.units for p in group), Decimal(0))
                  for key, group in groups.items() if any(p.units for p in group)}:
        raise ValueError("Existing Position units do not match the prior Transaction ledger; reconcile before CAS replacement.")
    rebuilt = []
    ambiguous = {}
    allocations = allocations or {}
    used = set()
    for key in sorted(set(groups) | set(observed)):
        group = sorted(groups.get(key, []), key=lambda p: p.id.slice)
        incoming = observed.get(key)
        units = incoming.units if incoming is not None else Decimal(0)
        if not units.is_finite() or units < 0:
            raise ValueError(f"Invalid observed holding units for {key}.")
        if incoming is None and any(p.units for p in group):
            raise ValueError(f"CAS omits an established active holding: {key}.")
        if not group:
            rebuilt.append(incoming)
        elif units == 0:
            # No live wealth remains, regardless of historic attribution.
            rebuilt.extend(Position(p.id, Decimal(0), purpose=p.purpose) for p in group)
        elif len(group) == 1:
            p = group[0]
            rebuilt.append(Position(p.id, units, purpose=p.purpose))
        elif prior_events.get(key, Counter()) == incoming_events.get(key, Counter()):
            if units != sum((p.units for p in group), Decimal(0)):
                raise ValueError(f"Shared holding units do not conserve for {key}.")
            rebuilt.extend(Position(p.id, p.units, purpose=p.purpose) for p in group)
        elif key in allocations:
            rebuilt.extend(accepted_allocation(key, allocations[key], old, incoming_transactions, purposes or set()))
            used.add(key)
        else:
            ambiguous[key] = review_rows(key, old, incoming_transactions)
    if ambiguous:
        raise SharedAttributionRequired(ambiguous)
    if set(allocations) != used:
        raise ValueError("Attribution rows must address changed shared holdings of this Investor only.")
    family = [p for p in existing if p.id.investor != investor] + rebuilt
    unassigned = sorted({physical_key(p) for p in rebuilt if p.units and not p.purpose})
    return family, unassigned
