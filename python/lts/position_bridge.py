"""Project established LPS slices into LTS without changing their economics.

LPS already owns exact units, NAV, market value and the accepted Purpose on
each Slice. The bridge only maps the primary Slice identity to the LTS name.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from lps.positions import Position


DEFAULT_SLICE = "Slice-1"


@dataclass(frozen=True, eq=False)
class LtsPositionId:
    """Identity of a Position inside the LTS model."""

    investor: str
    folio: str
    isin: str
    slice: str

    def __hash__(self) -> int:
        if self.slice == DEFAULT_SLICE:
            return hash((self.investor, self.folio, self.isin))
        return hash((self.investor, self.folio, self.isin, self.slice))

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, LtsPositionId):
            return (
                self.investor,
                self.folio,
                self.isin,
                self.slice,
            ) == (
                other.investor,
                other.folio,
                other.isin,
                other.slice,
            )
        if not (
            hasattr(other, "investor")
            and hasattr(other, "folio")
            and hasattr(other, "isin")
        ):
            return False
        other_slice = getattr(other, "slice", None)
        same_holding = (self.investor, self.folio, self.isin) == (
            other.investor,
            other.folio,
            other.isin,
        )
        if self.slice == DEFAULT_SLICE:
            if other_slice not in (None, DEFAULT_SLICE, "slice-1"):
                return False
            return same_holding
        if other_slice is None:
            return False
        return same_holding and self.slice == other_slice


@dataclass(frozen=True)
class LtsPosition:
    """An LTS-facing Position carrying the exact established Slice economics."""

    id: LtsPositionId
    units: Decimal
    nav: Decimal | None = None
    market_value: Decimal | None = None
    purpose: str | None = None


def _projected_slice(slice_name: str) -> str:
    """Map the LPS primary slice onto the LTS primary slice name."""
    if slice_name in {DEFAULT_SLICE, "slice-1"}:
        return DEFAULT_SLICE
    return slice_name


def bridge_positions(positions: list[Position]) -> list[LtsPosition]:
    """Preserve exact Slice units and attribution, mapping only the primary name."""
    result = []
    seen: set[LtsPositionId] = set()
    for position in positions:
        identity = LtsPositionId(
            investor=position.id.investor,
            folio=position.id.folio,
            isin=position.id.isin,
            slice=_projected_slice(position.id.slice),
        )
        if identity in seen:
            raise ValueError(f"Duplicate LTS Position identity: {identity}")
        seen.add(identity)
        result.append(LtsPosition(
            id=identity,
            units=position.units,
            nav=position.nav,
            market_value=position.market_value,
            purpose=position.purpose,
        ))
    return result


__all__ = [
    "DEFAULT_SLICE",
    "LtsPositionId",
    "LtsPosition",
    "bridge_positions",
]
