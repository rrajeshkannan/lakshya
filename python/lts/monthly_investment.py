"""Project the committed recurring funding plan onto frozen FINAL weights."""

from __future__ import annotations

import csv
from collections import defaultdict
from decimal import Decimal, ROUND_DOWN
from io import StringIO
from pathlib import Path
from typing import Mapping, Sequence

from lfs.reviewed_capital import cents, working_money
from .additional_investment import AdditionalInvestment, INVESTORS, investment_destinations
from .allocation_cascade import TransitionSlice
from .models import TargetFormation
from .purpose_allocation import validate_purpose_target_allocation

ZERO = Decimal("0")
CENT = Decimal("0.01")


def _first_investor_share(amount: Decimal) -> Decimal:
    # Floor the cumulative half-share: even-cent lines always split exactly;
    # successive odd cents alternate, leaving at most one paisa of imbalance.
    return (amount / 2).quantize(CENT, rounding=ROUND_DOWN)


def load_monthly_commitments(path: Path) -> dict[str, Decimal]:
    """Use the committed intent, not the additional-SIP delta or observed capital."""
    commitments = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            name = row["name"].strip()
            if not name or name in commitments:
                raise ValueError("Blank or duplicate monthly funding Purpose.")
            commitments[name] = working_money(row["monthly_plan"].strip() or "0")
    return commitments


def build_monthly_investments(
    formation: TargetFormation,
    commitments: Mapping[str, Decimal],
    slices: Sequence[TransitionSlice],
    folio_directory: Mapping[tuple[str, str, str], str],
    prior_investments: Sequence[AdditionalInvestment] = (),
) -> tuple[AdditionalInvestment, ...]:
    """Conserve each Purpose's monthly budget and equal family funding in paise.

    Round cumulative fund shares within each Purpose, then split each fund's
    payable amount using a cumulative half-share across the family. This
    prevents odd-paisa residuals from accumulating on one Investor.
    """
    validate_purpose_target_allocation(formation)
    weights = defaultdict(dict)
    for row in formation.rows:
        weights[row.purpose][row.isin] = row.target_weight
    if set(commitments) != set(weights):
        raise ValueError("Monthly commitment and FINAL Purpose coverage differs.")
    commitments = {name: working_money(amount) for name, amount in commitments.items()}
    lines: list[tuple[str, str, Decimal, Decimal]] = []
    for purpose in sorted(weights):
        budget = commitments[purpose]
        if not budget:
            continue
        funds = sorted(isin for isin, weight in weights[purpose].items() if weight > ZERO)
        weight_total = sum((weights[purpose][isin] for isin in funds), ZERO)
        cumulative = paid = ZERO
        for index, isin in enumerate(funds):
            exact = budget * weights[purpose][isin] / weight_total
            cumulative += exact
            rounded = budget if index == len(funds) - 1 else cents(cumulative)
            amount = rounded - paid
            paid = rounded
            if amount < ZERO:
                raise ValueError("Monthly allocation produced a negative amount.")
            lines.append((purpose, isin, exact, amount))
    destinations = investment_destinations(
        [(purpose, isin) for purpose, isin, _, _ in lines],
        slices, folio_directory, prior_investments,
    )
    rows = []
    family_paid = first_paid = ZERO
    for purpose, isin, exact, amount in lines:
        family_paid += amount
        first = _first_investor_share(family_paid) - first_paid
        first_paid += first
        for investor, share in zip(INVESTORS, (first, amount - first), strict=True):
            if share < ZERO:
                raise ValueError("Monthly Investor allocation produced a negative amount.")
            folio, slice_name = destinations[(investor, purpose, isin)]
            rows.append(AdditionalInvestment(investor, folio, isin, slice_name, purpose, exact / 2, share))
    actual = {name: ZERO for name in commitments}
    for row in rows:
        actual[row.purpose] += row.amount
    if actual != commitments:
        raise ValueError("Monthly investment plan does not conserve each Purpose budget.")
    total = sum(commitments.values(), ZERO)
    if family_paid != total or first_paid != _first_investor_share(total):
        raise ValueError("Monthly investment plan does not conserve the family funding split.")
    return tuple(rows)


def export_monthly_investments_csv(rows: Sequence[AdditionalInvestment]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["investor", "folio", "isin", "slice", "purpose",
                     "pre_rounding_monthly_amount", "monthly_sip_amount", "rounding_delta"])
    for row in rows:
        writer.writerow([row.investor, row.folio, row.isin, row.slice, row.purpose,
                         format(row.planned_value, "f"), format(row.amount, ".2f"),
                         format(row.amount - row.planned_value, "f")])
    return output.getvalue()
