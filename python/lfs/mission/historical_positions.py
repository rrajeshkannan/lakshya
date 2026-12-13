"""Historical Position snapshot formation owned by LFS.

LFS formation is evaluated at one explicit boundary.  This adapter turns
LPS transaction and NAV evidence into the Position state applicable at that
boundary, while preserving the accepted Purpose attribution already carried
by the established LPS Position state.

The resulting Position collection is intentionally ordinary LPS Position
objects.  Downstream MISSION code therefore consumes derived capital through
its existing Purpose-capital projection instead of learning valuation rules.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Mapping, Sequence

from lps.nav_evidence import NavEvidenceStore
from lps.positions import Position, reconstruct_positions
from lps.transactions import Transaction
from lps.valuation import value_positions


def build_positions_as_of(
    transactions: Sequence[Transaction],
    current_positions: Sequence[Position],
    *,
    formation_as_of: date,
    nav_dir: Path,
) -> list[Position]:
    """Form the factual Position snapshot applicable at ``formation_as_of``.

    Units come only from transactions dated on or before the formation
    boundary.  NAV and market value are observed at the same boundary using
    the latest recorded NAV on or before that date.  Purpose attribution is
    carried from the accepted current Position state because LPS does not yet
    persist effective-dated Purpose attribution history.
    """
    through = [
        transaction
        for transaction in transactions
        if transaction.transaction_date <= formation_as_of
    ]
    positions = reconstruct_positions(list(through))

    # At the observation boundary preserve accepted shared Slices instead of
    # collapsing their physical holding to the opening primary slice.
    # Effective-dated historical attribution is still a separate contract.
    groups = {}
    for position in current_positions:
        key = (position.id.investor, position.id.folio, position.id.isin)
        groups.setdefault(key, []).append(position)
    shared = {key: group for key, group in groups.items()
              if len(group) > 1 or group[0].id.slice != "slice-1"}
    later = {(t.investor, t.folio, t.isin) for t in transactions
             if t.transaction_date > formation_as_of and t.units}
    if set(shared) & later:
        raise ValueError("Historical shared-Slice attribution requires effective-dated evidence; do not infer it from the current book.")

    purpose_by_id = {
        position.id: position.purpose
        for position in current_positions
        if position.purpose
    }
    attributed = []
    seen_shared = set()
    for position in positions:
        key = (position.id.investor, position.id.folio, position.id.isin)
        if key in shared:
            group = shared[key]
            if sum((p.units for p in group), start=position.units * 0) != position.units:
                raise ValueError("Shared Slice units differ from the transaction-derived observation.")
            attributed.extend(Position(p.id, p.units, purpose=p.purpose) for p in group)
            seen_shared.add(key)
        else:
            attributed.append(Position(position.id, position.units, purpose=purpose_by_id.get(position.id)))
    if any(p.units for key in set(shared) - seen_shared for p in shared[key]):
        raise ValueError("Shared Slice holding is missing from the historical observation.")


    nav_stores: Mapping[str, NavEvidenceStore] = {
        position.id.isin: NavEvidenceStore(nav_dir / f"{position.id.isin}.json")
        for position in attributed
        if position.units != 0
    }
    return value_positions(attributed, nav_stores, formation_as_of)


__all__ = ["build_positions_as_of"]
