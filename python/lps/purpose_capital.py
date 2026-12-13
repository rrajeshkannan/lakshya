"""LPS projection of accepted Position capital by Purpose."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path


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


__all__ = ["purpose_capital_from_positions", "exact_purpose_capital_from_positions"]
