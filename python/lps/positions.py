"""First-class factual Position model owned by LPS."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .transactions import Transaction


PRIMARY_SLICE = "slice-1"
# LTS still names the primary virtual slice ``Slice-1``. Both names identify
# that same primary slice for set membership with an LTS position id.
_PRIMARY_SLICE_NAMES = frozenset({PRIMARY_SLICE, "Slice-1"})


@dataclass(frozen=True)
class PositionId:
    """Stable identity for a Position: investor|folio|isin|slice."""

    investor: str
    folio: str
    isin: str
    slice: str = PRIMARY_SLICE

    def __post_init__(self) -> None:
        if not self.slice.strip():
            raise ValueError("Position slice is required.")

    def __hash__(self) -> int:
        if self.slice in _PRIMARY_SLICE_NAMES:
            return hash((self.investor, self.folio, self.isin))
        return hash((self.investor, self.folio, self.isin, self.slice))

    @property
    def key(self) -> str:
        """Canonical 4-part identity."""
        return f"{self.investor}|{self.folio}|{self.isin}|{self.slice}"


@dataclass(frozen=True)
class Position:
    """Established factual Position owned by LPS.

    Units are reconstructed from transaction history. NAV and market value
    are valuation observations. Purpose is an accepted human attribution and
    therefore belongs to the established Position state.
    """

    id: PositionId
    units: Decimal
    nav: Decimal | None = None
    market_value: Decimal | None = None
    purpose: str | None = None


def physical_key(value: Position | Transaction) -> tuple[str, str, str]:
    """Physical identity deliberately excludes the virtual Purpose Slice."""
    identity = value.id if isinstance(value, Position) else value
    return identity.investor, identity.folio, identity.isin


def physical_position_totals(positions) -> dict[tuple[str, str, str], Decimal]:
    """Exact live physical totals; inactive rows contribute no wealth."""
    totals = defaultdict(Decimal)
    seen = set()
    for p in positions:
        if p.id.key in seen:
            raise ValueError("Duplicate established Position identity.")
        seen.add(p.id.key)
        if not p.units.is_finite() or p.units < 0:
            raise ValueError("Invalid established Position units.")
        totals[physical_key(p)] += p.units
    return {k: v for k, v in totals.items() if v}


def physical_transaction_totals(transactions) -> dict[tuple[str, str, str], Decimal]:
    totals = defaultdict(Decimal)
    for t in transactions:
        if t.units is not None:
            if not t.units.is_finite():
                raise ValueError("Invalid Transaction units.")
            totals[physical_key(t)] += t.units
    return {k: v for k, v in totals.items() if v}


def validate_physical_book(positions, transactions, *, mismatch_message="Established Position units disagree with the Transaction ledger.") -> None:
    """No synthetic unit movement, no negative holdings, no dropped live units."""
    if physical_position_totals(positions) != physical_transaction_totals(transactions):
        raise ValueError(mismatch_message)


def reconstruct_positions(
    transactions: list[Transaction],
) -> list[Position]:
    """Group transactions by Position identity and derive net units held."""
    units_by_id: dict[PositionId, Decimal] = defaultdict(lambda: Decimal("0"))

    for transaction in transactions:
        position_id = PositionId(
            investor=transaction.investor,
            folio=transaction.folio,
            isin=transaction.isin,
        )
        if transaction.units is not None:
            units_by_id[position_id] += transaction.units

    return [
        Position(id=position_id, units=units)
        for position_id, units in sorted(
            units_by_id.items(),
            key=lambda item: (
                item[0].investor,
                item[0].folio,
                item[0].isin,
                item[0].slice,
            ),
        )
    ]


__all__ = ["PRIMARY_SLICE", "PositionId", "Position", "reconstruct_positions", "physical_key",
           "physical_position_totals", "physical_transaction_totals", "validate_physical_book"]
