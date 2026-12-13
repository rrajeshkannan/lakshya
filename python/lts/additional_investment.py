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


def investment_destinations(
    keys: Sequence[tuple[str, str]],
    slices: Sequence[TransitionSlice],
    folio_directory: Mapping[tuple[str, str, str], str],
    prior_investments: Sequence[AdditionalInvestment] = (),
) -> dict[tuple[str, str, str], tuple[str, str]]:
    """Resolve the same Purpose-dedicated destinations for both funding plans."""
    from .allocation_cascade import new_folio_name

    projected: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in slices:
        key = (row.target_investor, row.target_folio, row.target_isin)
        projected.setdefault(key, {})[row.purpose] = row.target_slice
    prior = {}
    for row in prior_investments:
        projected.setdefault((row.investor, row.folio, row.isin), {})[row.purpose] = row.slice
        prior[(row.investor, row.purpose, row.isin)] = (row.folio, row.slice)

    result = {}
    for investor in INVESTORS:
        for purpose, isin in keys:
            key = (investor, purpose, isin)
            existing = folio_directory.get(key)
            if key in prior:
                folio = prior[key][0]
            elif existing is not None and set(projected.get((investor, existing, isin), {})) <= {purpose}:
                folio = existing
            else:
                folio = new_folio_name(investor, purpose, isin)
            purposes = projected.setdefault((investor, folio, isin), {})
            if set(purposes) - {purpose}:
                raise ValueError("Prospective investment folio is not Purpose-dedicated.")
            slice_name = purposes.setdefault(purpose, "slice-1")
            result[key] = (folio, slice_name)
    return result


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
    total = working_money(total)
    if not total:
        return ()
    if any(not value.is_finite() or value < ZERO for value in funding.values()):
        raise ValueError("Additional investment funding must be finite and nonnegative.")
    keys = sorted(key for key, value in funding.items() if value > ZERO)
    if not keys or abs(sum(funding.values(), ZERO) - total) > Decimal("0.00000001"):
        raise ValueError("Additional investment funding does not match the commitment.")
    destinations = investment_destinations(keys, slices, folio_directory)
    # Round cumulative FAMILY amounts first, then split each cumulative
    # payable total. Both investors' cumulative budgets are monotone,
    # including the odd-paisa final budget, so no negative final line.
    by_investor = {investor: [] for investor in INVESTORS}
    cumulative = previous_family = previous_first = ZERO
    for index, (purpose, isin) in enumerate(keys):
        value = funding[(purpose, isin)]
        cumulative += value
        family = total if index == len(keys) - 1 else min(total, cents(cumulative))
        first = cents(family / 2)
        shares = (first - previous_first, family - previous_family - (first - previous_first))
        for investor, amount in zip(INVESTORS, shares, strict=True):
            if amount < ZERO:
                raise ValueError("Additional investment rounding produced a negative amount.")
            folio, slice_name = destinations[(investor, purpose, isin)]
            by_investor[investor].append(AdditionalInvestment(investor, folio, isin, slice_name, purpose, value / 2, amount))
        previous_family, previous_first = family, first
    rows = [row for investor in INVESTORS for row in by_investor[investor]]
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
