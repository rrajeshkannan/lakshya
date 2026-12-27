"""Reprice the LPS book at an as-of date, then reconcile transition orders."""

from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path

from core.operator_output import display_path, outcome, run_cli
from lps.nav_engine import ensure_nav_coverage
from lps.position_persistence import read_positions
from lps.positions import Position
from lps.reconciliation import (
    DEFAULT_MANIFEST_PATH,
    DEFAULT_POSITIONS_PATH,
    DEFAULT_TRANSACTIONS_PATH,
    reconcile,
)
from lps.transaction_persistence import read_transactions
from lps.valuator import reprice_position_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
NAV_DIR = DATA_ROOT / "nav"
SETTLEMENT_MAPPING_PATH = DATA_ROOT / "lps" / "settlement_mapping.csv"


def _ledger_counts(positions: list[Position]) -> tuple[int, int, int]:
    holdings = {
        (position.id.investor, position.id.folio, position.id.isin)
        for position in positions
    }
    active = [position for position in positions if position.units > Decimal("0")]
    active_holdings = {(p.id.investor, p.id.folio, p.id.isin) for p in active}
    return len(active_holdings), len(active), len(holdings - active_holdings)


def run(as_of: date, *, attribution_path=None, review_path=None, review_holdings=()) -> None:
    """Fetch NAV coverage, reprice the book, then reconcile settlements."""
    transactions = read_transactions(DEFAULT_TRANSACTIONS_PATH)
    if any(t.units and t.transaction_date > as_of for t in transactions):
        raise ValueError("Transaction evidence extends beyond the observation date.")
    current = read_positions(DEFAULT_POSITIONS_PATH)
    isins = list(
        dict.fromkeys(position.id.isin for position in current if position.units != 0)
    )
    ensure_nav_coverage(as_of=as_of, isins=isins, data_root=DATA_ROOT)
    reprice_position_file(DEFAULT_POSITIONS_PATH, as_of=as_of, nav_dir=NAV_DIR)
    result = reconcile(
        manifest_path=DEFAULT_MANIFEST_PATH,
        transactions_path=DEFAULT_TRANSACTIONS_PATH,
        positions_path=DEFAULT_POSITIONS_PATH,
        settlement_mapping_path=SETTLEMENT_MAPPING_PATH,
        observation_as_of=as_of,
    )
    # Attribute observed purchases only after their order lineage has been reconciled.
    from lps.observed_attribution import reconcile_attribution
    attribution = reconcile_attribution(data_root=DATA_ROOT, as_of=as_of,
                                        allocation_path=attribution_path, review_path=review_path,
                                        review_holdings=review_holdings)
    positions = read_positions(DEFAULT_POSITIONS_PATH)
    holdings, active_slices, historical_holdings = _ledger_counts(positions)
    book = sum(
        (position.market_value or Decimal("0") for position in positions if position.units != 0),
        Decimal("0"),
    )

    print("LPS valuation and reconciliation")
    print(f"Valuation as of: {as_of.isoformat()}")
    print("Position ledger")
    print(f"  Active holdings: {holdings}")
    print(f"  Historical zero-unit holdings: {historical_holdings}")
    print(f"  Active slices: {active_slices}")
    print(f"  Market value (INR): {book:.2f}")
    print("Transition orders")
    print(f"  Pending: {result.pending}")
    print(f"  Partially redeemed: {result.partial}")
    print(f"  Fully redeemed, awaiting explicit closure: {result.fulfilled}")
    print(f"  Execution closed: {result.settled}")
    for row in result.progress:
        print(f"  {row['order_id']}: redeemed {row['redeemed_units']}/{row['planned_units']} units; "
              f"remaining {row['remaining_units']}; purchased {row['purchased_units']} units; "
              f"recorded redemption {row['recorded_redemption_amount']} "
              f"({row['redemption_amount_basis']}), purchase {row['recorded_purchase_amount']}, "
              f"difference {row['recorded_amount_difference']}")
    for issue in result.unresolved:
        print(f"  Unresolved: {issue}")
    for holding in attribution["promoted"]:
        print("  Accepted observed attribution: " + "|".join(holding))
    for item in attribution["exceptions"]:
        print("  Attribution review: " + "|".join(item["holding"]) + " — " + item["reason"])
    if result.manifest_present:
        print(f"Transition plan as of: {result.as_of}")
        print(f"Reconciled against observation: {as_of.isoformat()}")
    else:
        print("No prior transition manifest to reconcile.")
    open_orders = result.pending + result.partial + result.fulfilled
    attention = []
    if open_orders:
        attention.append(f"{open_orders} orders still open; reconcile or explicitly retire before Formation.")
    if attribution["exceptions"]:
        attention.append(f"{len(attribution['exceptions'])} holdings require attribution review before Formation.")
    if result.unresolved:
        attention.append("Review unresolved evidence or recorded differences above; preserve actuals.")
    inspect = [display_path(DEFAULT_TRANSACTIONS_PATH, PROJECT_ROOT),
               display_path(DEFAULT_POSITIONS_PATH, PROJECT_ROOT)]
    if result.manifest_present:
        inspect.append(display_path(DEFAULT_MANIFEST_PATH, PROJECT_ROOT))
        if SETTLEMENT_MAPPING_PATH.is_file():
            inspect.append(display_path(SETTLEMENT_MAPPING_PATH, PROJECT_ROOT))
    if review_path and attribution["exceptions"]:
        inspect.append(display_path(review_path, PROJECT_ROOT) + " — editable attribution review")
    if open_orders or attribution["exceptions"]:
        next_step = "Resolve attribution and/or reconcile actuals using Step 2 of the annual runbook; rerun LPS."
    elif result.unresolved:
        next_step = "Review evidence differences with the family before proceeding to Step 3."
    else:
        next_step = ("Review funds_in_scope.csv and purpose.csv (Step 3), then "
                     f"run:\n  python -m lfs.runner --as-of {as_of.isoformat()} --workers 2")
    outcome(f"LPS observation completed at {as_of.isoformat()}.",
            attention=attention, inspect=inspect, next_step=next_step)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--accept-retained", metavar="MANIFEST_SHA256",
                        help="Explicitly accept fully retained attribution from the reviewed LTS manifest; no valuation or settlement run.")
    parser.add_argument("--attribution", type=Path, help="Accept an evidence-bound human allocation CSV.")
    parser.add_argument("--review-output", type=Path, help="Generate local review CSV for unresolved holdings.")
    parser.add_argument("--review-holding", action="append", default=[], metavar="INVESTOR|FOLIO|ISIN", help="Explicitly review an observed holding, including Purpose closure.")
    args = parser.parse_args()
    holdings = [tuple(value.split("|")) for value in args.review_holding]
    if any(len(key) != 3 or not all(key) for key in holdings):
        parser.error("--review-holding requires INVESTOR|FOLIO|ISIN")
    if args.accept_retained and (args.attribution or args.review_output or holdings):
        parser.error("Retained acceptance is a separate operation.")
    if args.accept_retained:
        from lps.attribution_promotion import promote_retained
        receipt = promote_retained(data_root=DATA_ROOT, as_of=args.as_of,
                                   accepted_manifest_sha256=args.accept_retained)
        print(f"Accepted fully retained holdings: {receipt['promoted_holdings']}")
        deferred = receipt["deferred_holdings"]
        print(f"Deferred holdings: {len(deferred)}")
        for item in deferred:
            print("  " + "|".join(item["holding"]) + " — " + item["reason"])
        archive = DATA_ROOT / "lps" / "attribution_acceptances" / args.accept_retained
        outcome(f"Retained attribution accepted for {args.as_of.isoformat()}; no physical transactions placed.",
                attention=["Deferred holdings require observed execution evidence before attribution."]
                          if deferred else [],
                inspect=[display_path(archive / "acceptance.json", PROJECT_ROOT),
                         display_path(DEFAULT_POSITIONS_PATH, PROJECT_ROOT)],
                next_step="Archive the approved plan and receipt, then follow Step 7. Recheck actual purchase rules "
                          "before execution; reconcile observed transactions in LPS.")
    else:
        run(args.as_of, attribution_path=args.attribution, review_path=args.review_output,
            review_holdings=holdings)


if __name__ == "__main__":
    run_cli(main, root=PROJECT_ROOT, runner="lps",
            next_step="Resolve the reported issue using the annual runbook; do not proceed to Formation or execution.")


__all__ = ["main", "run"]
