"""FUND weak-Pareto gate immediately before TEAM formation."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

import pandas as pd

from core.dominance import Dimension, dominates, non_dominated_frontier
from core.drawdown_severity import calculate_protection
from core.elevation import calculate_elevation
from core.models import Fund

from .comparator_surface import ROLLING_HORIZONS, ROLLING_METRICS, fund_team_dimensions


FundDominanceEvent = Callable[[Fund, Fund], None]


def fund_comparator_values(
    fund: Fund,
    nav: pd.DataFrame,
) -> tuple[Fund, dict[str, float | None]]:
    """Map one Fund's NAV history onto the declared FUND/TEAM gate surface."""
    elevation = calculate_elevation(nav)
    protection = calculate_protection(nav)

    values: dict[str, float | None] = {}
    for horizon in ROLLING_HORIZONS:
        evidence = getattr(elevation, f"rolling_{horizon}y")
        for metric in ROLLING_METRICS:
            values[f"elevation_{horizon}y_{metric}"] = (
                None if evidence is None else getattr(evidence, metric)
            )

    for metric in (
        "median_severity_pct",
        "percentile_75_severity_pct",
        "percentile_90_severity_pct",
        "percentile_95_severity_pct",
        "percentile_99_severity_pct",
        "maximum_severity_pct",
    ):
        values[f"protection_{metric}"] = getattr(protection, metric)

    for threshold in (5, 10, 15, 20, 25, 30):
        values[f"protection_pct_days_at_or_above_{threshold}"] = (
            protection.pct_days_at_or_above_threshold[threshold]
        )

    expected = {dimension.name for dimension in fund_team_dimensions()}
    if set(values) != expected:
        raise AssertionError("Fund comparator surface does not match the declared gate dimensions.")

    return fund, values


def _audit_rows(loser, loser_values, dominator, dominator_values, dimensions):
    rows = []
    for dimension in dimensions:
        loser_value = loser_values.get(dimension.name)
        dominator_value = dominator_values.get(dimension.name)
        if loser_value is None or dominator_value is None:
            comparison = "missing"
        elif dimension.direction == "up":
            comparison = "dominator_ge_loser" if dominator_value >= loser_value else "dominator_lt_loser"
        else:
            comparison = "dominator_le_loser" if dominator_value <= loser_value else "dominator_gt_loser"
        rows.append({
            "loser": loser.isin, "dominator": dominator.isin,
            "dimension": dimension.name, "direction": dimension.direction,
            "loser_value": loser_value, "dominator_value": dominator_value,
            "comparison": comparison,
        })
    return rows


def fund_dominance_audit_rows(
    funds: Iterable[Fund],
    fund_histories: Mapping[str, pd.DataFrame],
    dimensions: tuple[Dimension, ...] | None = None,
) -> list[dict[str, object]]:
    """Standalone audit API; the production gate emits the same rows in one pass."""
    rows = []
    fund_frontier_from_histories(funds, fund_histories, dimensions, audit_rows=rows)
    return rows


def fund_frontier_from_histories(
    funds: Iterable[Fund],
    fund_histories: Mapping[str, pd.DataFrame],
    dimensions: tuple[Dimension, ...] | None = None,
    *,
    on_dominated: FundDominanceEvent | None = None,
    audit_rows: list[dict[str, object]] | None = None,
) -> list[Fund]:
    """Compute each Fund surface once; audit is a projection of gate evidence."""
    selected_dimensions = fund_team_dimensions() if dimensions is None else dimensions
    candidates = [fund_comparator_values(fund, fund_histories[fund.isin]) for fund in funds]
    frontier_values = non_dominated_frontier([values for _, values in candidates], selected_dimensions)
    frontier_ids = {id(values) for values in frontier_values}
    if on_dominated is not None or audit_rows is not None:
        for loser, loser_values in candidates:
            if id(loser_values) in frontier_ids:
                continue
            witness = next(((fund, values) for fund, values in candidates
                            if fund is not loser and dominates(values, loser_values, selected_dimensions)), None)
            if witness is None:
                raise AssertionError(f"FUND frontier inconsistency: non-frontier fund has no dominator: {loser.isin}")
            dominator, dominator_values = witness
            if on_dominated is not None:
                on_dominated(loser, dominator)
            if audit_rows is not None:
                audit_rows.extend(_audit_rows(loser, loser_values, dominator, dominator_values, selected_dimensions))
    return [fund for fund, values in candidates if id(values) in frontier_ids]
