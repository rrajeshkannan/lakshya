"""Conditional equity-tax planning scenario for the proposed redemption book.

Use historical FIFO acquisition amounts on sellable lots, by source investor.
Other assets are reported separately; Lakshya is not a tax assessment engine.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Sequence

from lps.funds_in_scope import load_fund_scope_rows
from lps.positions import PositionId
from lps.transaction_persistence import read_transactions

from .allocation_cascade import redemption_lock_reason
from .fund_metadata import FundClassification, classify_scope_row
from .lots import HoldingLot, fifo_holding_lots

ZERO = Decimal("0")
PAISE = Decimal("0.01")
EXEMPTION = Decimal("125000")
LTCG_RATE = Decimal("0.125")
INVESTORS = ("Amma", "Appanna")
RULE = "=" * 68


@dataclass(frozen=True)
class InvestorTax:
    investor: str
    proceeds: Decimal
    cost: Decimal
    other_proceeds: Decimal = ZERO
    other_cost: Decimal = ZERO

    @property
    def gain(self) -> Decimal:
        return self.proceeds - self.cost

    @property
    def equity_gain(self) -> Decimal:
        return self.gain - (self.other_proceeds - self.other_cost)

    @property
    def taxable(self) -> Decimal:
        excess = self.equity_gain - EXEMPTION
        return excess if excess > ZERO else ZERO

    @property
    def tax(self) -> Decimal:
        return (self.taxable * LTCG_RATE).quantize(PAISE, rounding=ROUND_HALF_EVEN)


def format_inr(amount: Decimal) -> str:
    """Format a rupee amount with Indian digit grouping and two paise places."""
    quantized = amount.quantize(PAISE, rounding=ROUND_HALF_EVEN)
    sign = "-" if quantized < ZERO else ""
    whole, frac = f"{abs(quantized):.2f}".split(".")
    if len(whole) > 3:
        tail = whole[-3:]
        head = whole[:-3]
        groups: list[str] = []
        while head:
            groups.append(head[-2:])
            head = head[:-2]
        whole = ",".join(reversed(groups)) + "," + tail
    return f"{sign}₹{whole}.{frac}"


def _unit_cost(lot: HoldingLot) -> Decimal:
    if lot.units_acquired <= ZERO:
        raise ValueError(f"Acquisition lot has no units: {lot.source_description}")
    if lot.transaction_amount is not None:
        return lot.transaction_amount / lot.units_acquired
    if lot.transaction_price is not None:
        return lot.transaction_price
    raise ValueError(
        "Acquisition lot has no amount and no price: "
        f"{lot.transaction_date.isoformat()} {lot.source_description}"
    )


def _redeem_cost(
    lots: tuple[HoldingLot, ...],
    *,
    holding_units: Decimal,
    redeemed_units: Decimal,
    as_of: date,
    classification: FundClassification,
) -> Decimal:
    """FIFO cost of ``redeemed_units``, taken from lots the lock rules allow to be sold."""
    if redeemed_units <= ZERO:
        return ZERO
    lot_units = sum((lot.units_remaining for lot in lots), ZERO)
    if lot_units <= ZERO:
        raise ValueError("Redeemed holding has no remaining acquisition lots.")
    if lot_units != holding_units:
        raise ValueError("Materialized holding units disagree with the FIFO acquisition lots.")
    sellable: list[tuple[Decimal, Decimal]] = []
    for lot in lots:
        reason = redemption_lock_reason(
            lot.transaction_date,
            as_of,
            is_elss=classification.is_elss,
            asset_class=classification.asset_class,
        )
        if reason is not None:
            continue
        if lot.units_remaining > ZERO:
            sellable.append((lot.units_remaining, _unit_cost(lot)))
    remaining = redeemed_units
    cost = ZERO
    for units, unit_cost in sellable:
        take = min(units, remaining)
        cost += take * unit_cost
        remaining -= take
        if remaining <= ZERO:
            break
    if remaining > ZERO:
        raise ValueError(
            "Redeemed units exceed the unlocked FIFO lots available for cost: "
            f"short {remaining} units."
        )
    return cost


def _load_classifications(fund_scope_path: Path) -> dict[str, FundClassification]:
    return {
        row["isin"]: classify_scope_row(row)
        for row in load_fund_scope_rows(fund_scope_path)
    }


def investor_tax_from_slices(
    slice_rows: Sequence[dict[str, str]],
    *,
    transactions_path: Path,
    fund_scope_path: Path,
    as_of: date,
) -> tuple[InvestorTax, ...]:
    """Sum redemption proceeds and FIFO cost by the investor who sells."""
    holdings: dict[tuple[str, str, str], dict[str, Decimal]] = defaultdict(
        lambda: {"units": ZERO, "redeemed_units": ZERO, "proceeds": ZERO}
    )
    for row in slice_rows:
        key = (row["current_investor"].strip(), row["current_folio"].strip(), row["current_isin"].strip())
        units = Decimal(row["units"])
        holdings[key]["units"] += units
        if row["disposition"].strip() == "REDEEM":
            holdings[key]["redeemed_units"] += units
            holdings[key]["proceeds"] += Decimal(row["market_value"])

    classifications = _load_classifications(fund_scope_path)
    transactions = read_transactions(transactions_path)
    proceeds = {name: ZERO for name in INVESTORS}
    cost = {name: ZERO for name in INVESTORS}
    other_proceeds = defaultdict(lambda: ZERO)
    other_cost = defaultdict(lambda: ZERO)
    for (investor, folio, isin), totals in holdings.items():
        if totals["redeemed_units"] <= ZERO:
            continue
        if investor not in proceeds:
            proceeds[investor] = ZERO
            cost[investor] = ZERO
        try:
            classification = classifications[isin]
        except KeyError as exc:
            raise KeyError(f"No fund classification for redeemed ISIN {isin}") from exc
        lots = fifo_holding_lots(
            transactions,
            PositionId(investor, folio, isin),
            as_of=as_of,
        )
        proceeds[investor] += totals["proceeds"]
        acquisition_cost = _redeem_cost(
            lots,
            holding_units=totals["units"],
            redeemed_units=totals["redeemed_units"],
            as_of=as_of,
            classification=classification,
        )
        cost[investor] += acquisition_cost
        # Analytical asset classification is not proof of tax eligibility.
        # Never let a debt or other non-equity gain consume the equity allowance.
        if classification.asset_class.strip().lower() != "equity":
            other_proceeds[investor] += totals["proceeds"]
            other_cost[investor] += acquisition_cost
    names = list(INVESTORS) + sorted(set(proceeds) - set(INVESTORS))
    return tuple(
        InvestorTax(name, proceeds[name], cost[name], other_proceeds[name], other_cost[name])
        for name in names
    )


def render_tax_preflight(results: tuple[InvestorTax, ...], *, as_of: date) -> str:
    """Describe planned gains and a conditional equity-only reference scenario."""
    year = as_of.year if as_of.month >= 4 else as_of.year - 1
    lines = [
        RULE,
        f"LTS TAX PREFLIGHT — FY {year}-{(year + 1) % 100:02d}",
        f"Plan observation date: {as_of.isoformat()} (not execution date)",
        RULE,
        f"Reference scenario (FY 2026-27): {LTCG_RATE * 100:g}% on qualifying equity long-term gains",
        f"above {format_inr(EXEMPTION)} per investor, assuming the full allowance remains.",
        "Confirm the applicable tax year, classification and rates before use.",
        "The reference parameters are not automatically updated for later years.",
        "",
    ]
    family_tax = ZERO
    for index, result in enumerate(results, start=1):
        lines.append(f"--- INVESTOR {index}: {result.investor.upper()} ---")
        amounts = (
            ("Planned gross redemption", result.proceeds),
            ("Historical FIFO acquisition cost", result.cost),
            ("Estimated gain/loss (all funds)", result.gain),
            ("Equity redemption proceeds", result.proceeds - result.other_proceeds),
            ("Equity acquisition cost", result.cost - result.other_cost),
            ("Equity gain/loss", result.equity_gain),
            ("Debt/other redemption proceeds", result.other_proceeds),
            ("Debt/other acquisition cost", result.other_cost),
            ("Debt/other gain/loss", result.other_proceeds - result.other_cost),
            ("Conditional equity tax estimate", result.tax),
        )
        for label, amount in amounts:
            lines.append(f" {label:<34} {format_inr(amount)}")
        if result.other_proceeds or result.other_cost:
            lines.append(" REVIEW_REQUIRED: debt/other tax is not estimated.")
        lines.append("")
        family_tax += result.tax
    lines.extend([
        RULE,
        f" TOTAL CONDITIONAL EQUITY TAX ESTIMATE: {format_inr(family_tax)}",
        " This is not total tax liability or an advance-tax payment instruction.",
        RULE,
        " REVIEW_REQUIRED before execution:",
        " - Confirm remaining annual allowance and all taxpayer-level gains/losses.",
        " - Confirm tax eligibility and actual sale date, proceeds and costs.",
        " - Historical FIFO cost excludes grandfathering (pre-February 2018)",
        "   and other tax-basis adjustments.",
        " - Estimate excludes exit costs, surcharge, cess and other income effects.",
        " - Obtain separate tax estimates for debt/other redemptions.",
        "",
    ])
    return "\n".join(lines)


def write_tax_preflight_report(
    *,
    slices_path: Path,
    transactions_path: Path,
    fund_scope_path: Path,
    as_of: date,
    destination: Path,
) -> tuple[Path, str]:
    """Read cascade slices and write the conditional tax planning report."""
    with slices_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    text = render_tax_preflight(investor_tax_from_slices(
        rows,
        transactions_path=transactions_path,
        fund_scope_path=fund_scope_path,
        as_of=as_of,
    ), as_of=as_of)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(destination)
    return destination, text


__all__ = [
    "EXEMPTION",
    "LTCG_RATE",
    "InvestorTax",
    "format_inr",
    "investor_tax_from_slices",
    "render_tax_preflight",
    "write_tax_preflight_report",
]
