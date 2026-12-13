"""Amount-based prospective funding, separate from observed units and lots."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
from io import StringIO
from typing import Mapping, Sequence, TYPE_CHECKING

from lfs.reviewed_capital import cents, working_money

if TYPE_CHECKING:
    from .allocation_cascade import TransitionSlice

ZERO = Decimal("0")
INVESTORS = ("Amma", "Appanna")


@dataclass(frozen=True)
class AdditionalInvestment:
    investor: str
    folio: str
    isin: str
    slice: str
    purpose: str
    planned_value: Decimal
    amount: Decimal


def build_additional_investments(
    funding: Mapping[tuple[str, str], Decimal],
    total: Decimal,
    slices: Sequence[TransitionSlice],
    folio_directory: Mapping[tuple[str, str, str], str],
) -> tuple[AdditionalInvestment, ...]:
    """Route new money 50:50, preserving a separate exact and paise amount.

    Allocate half of each economic funding gap to each investor. Cumulative
    rounding preserves the committed total and the investor split to within
    one paisa. No target units or future NAV are asserted.
    """
    from .allocation_cascade import new_folio_name

    total = working_money(total)
    if not total:
        return ()
    keys = sorted(key for key, value in funding.items() if value > ZERO)
    if not keys or abs(sum(funding.values(), ZERO) - total) > Decimal("0.00000001"):
        raise ValueError("Additional investment funding does not match the commitment.")
    projected: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in slices:
        key = (row.target_investor, row.target_folio, row.target_isin)
        projected.setdefault(key, {})[row.purpose] = row.target_slice

    rows: list[AdditionalInvestment] = []
    first_budget = cents(total / 2)
    for investor, budget in zip(INVESTORS, (first_budget, total - first_budget), strict=True):
        cumulative = ZERO
        paid = ZERO
        for index, (purpose, isin) in enumerate(keys):
            value = funding[(purpose, isin)] / 2
            cumulative += value
            rounded = budget if index == len(keys) - 1 else cents(cumulative)
            amount = rounded - paid
            paid = rounded
            if amount < ZERO:
                raise ValueError("Additional investment rounding produced a negative amount.")
            existing = folio_directory.get((investor, purpose, isin))
            # Current dedication is not sufficient if the proposed annual
            # re-slicing makes that physical holding serve another Purpose.
            if existing is not None and set(projected.get((investor, existing, isin), {})) <= {purpose}:
                folio = existing
            else:
                folio = new_folio_name(investor, purpose, isin)
            target = (investor, folio, isin)
            purposes = projected.setdefault(target, {})
            if set(purposes) - {purpose}:
                raise ValueError("Prospective investment folio is not Purpose-dedicated.")
            slice_name = purposes.setdefault(purpose, "slice-1")
            rows.append(AdditionalInvestment(investor, folio, isin, slice_name, purpose, value, amount))
        if paid != budget:
            raise ValueError("Additional investment Investor budget is not conserved.")
    if sum((row.amount for row in rows), ZERO) != total:
        raise ValueError("Additional investment plan does not conserve committed money.")
    return tuple(rows)


def export_additional_investments_csv(rows: Sequence[AdditionalInvestment]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["investor", "folio", "isin", "slice", "purpose",
                     "pre_rounding_amount", "investment_amount", "rounding_delta"])
    for row in rows:
        writer.writerow([row.investor, row.folio, row.isin, row.slice, row.purpose,
                         format(row.planned_value, "f"), format(row.amount, ".2f"),
                         format(row.amount - row.planned_value, "f")])
    return output.getvalue()
