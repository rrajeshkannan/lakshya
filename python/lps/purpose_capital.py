"""LPS projection of accepted Position capital by Purpose."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Mapping


REQUIRED_POSITION_FIELDS = {
    "investor",
    "folio",
    "isin",
    "units",
    "nav",
    "market_value",
    "purpose",
}
OPTIONAL_POSITION_FIELDS = {"slice"}


def exact_purpose_capital_from_positions(path: Path) -> dict[str, Decimal]:
    """Aggregate valued Positions into Purpose capital.

    Only established Positions with an accepted Purpose and market value
    contribute. Unattributed Positions remain visible to LPS but are not
    silently assigned to a Purpose.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        accepted = REQUIRED_POSITION_FIELDS | OPTIONAL_POSITION_FIELDS
        if not REQUIRED_POSITION_FIELDS <= fields <= accepted:
            raise ValueError("Positions file has an unexpected column layout.")

        result: dict[str, Decimal] = {}
        for row in reader:
            units = Decimal(row["units"])
            if not units.is_finite() or units < 0:
                raise ValueError("Invalid Position units in capital evidence.")
            if units == 0:
                continue
            purpose = row["purpose"].strip()
            market_value = row["market_value"].strip()
            if not purpose:
                continue
            if not market_value:
                raise ValueError(
                    f"Position assigned to Purpose {purpose!r} has no market value: "
                    f"{row['investor']}/{row['folio']}/{row['isin']}"
                )
            value = Decimal(market_value)
            if not value.is_finite() or value < 0:
                raise ValueError(f"Invalid market value for Position: {row}")
            result[purpose] = result.get(purpose, Decimal("0")) + value

    return dict(sorted(result.items()))


def purpose_capital_from_positions(path: Path) -> dict[str, float]:
    """Convert exact observed capital for floating-point analytical consumers."""
    return {purpose: float(value) for purpose, value in exact_purpose_capital_from_positions(path).items()}


def complete_purpose_capital(
    observed: Mapping[str, Decimal], purpose_names: Iterable[str]
) -> dict[str, Decimal]:
    """Project sparse observed capital onto declared active Purpose identities.

    Only the absence of a Position is zero. Invalid observed amounts are not
    defaulted, and orphaned active allocations must be resolved explicitly.
    """
    names = set(purpose_names)
    if not names or "" in names:
        raise ValueError("Declared Purpose coverage must be nonempty.")
    extra = set(observed) - names
    if extra:
        raise ValueError(f"Observed capital belongs to undeclared Purposes: {sorted(extra)}")
    for name, value in observed.items():
        if not value.is_finite() or value < 0:
            raise ValueError(f"Invalid observed capital for Purpose: {name}")
    return {name: observed.get(name, Decimal("0")) for name in sorted(names)}


__all__ = ["purpose_capital_from_positions", "exact_purpose_capital_from_positions", "complete_purpose_capital"]
