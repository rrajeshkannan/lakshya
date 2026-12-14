"""Valuation of LPS Positions at an observation date."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Mapping

from .nav_evidence import NavEvidenceStore
from .positions import Position


def value_position(
    position: Position,
    nav_store: NavEvidenceStore,
    valuation_as_of_date: date,
) -> Position:
    """Return the Position enriched with its applicable NAV and market value."""
    if position.units == 0:
        return position

    _observation_date, nav = nav_store.as_of(valuation_as_of_date)
    return _valued(position, Decimal(str(nav)))


def _valued(position: Position, nav_decimal: Decimal) -> Position:
    return Position(
        id=position.id,
        units=position.units,
        nav=nav_decimal,
        market_value=position.units * nav_decimal,
        purpose=position.purpose,
    )


def value_positions(
    positions: list[Position],
    nav_stores: Mapping[str, NavEvidenceStore],
    valuation_as_of_date: date,
) -> list[Position]:
    """Value every Position, retaining zero-unit historical Positions."""
    valued = []
    applicable: dict[str, Decimal] = {}
    for position in positions:
        if position.units == 0:
            valued.append(position)
            continue

        isin = position.id.isin
        if isin not in applicable:
            try:
                store = nav_stores[isin]
            except KeyError as exc:
                raise KeyError(f"No NAV evidence store for ISIN {isin}") from exc
            _, nav = store.as_of(valuation_as_of_date)
            applicable[isin] = Decimal(str(nav))
        valued.append(_valued(position, applicable[isin]))

    return valued


def total_market_value(positions: list[Position]) -> Decimal:
    """Return total market value represented by active Positions."""
    return sum(
        (
            position.market_value or Decimal("0")
            for position in positions
            if position.units != 0
        ),
        Decimal("0"),
    )


__all__ = ["value_position", "value_positions", "total_market_value"]
