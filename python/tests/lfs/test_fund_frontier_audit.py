"""[lakshya] Tests for FUND Pareto elimination observability."""

from core.dominance import Dimension
from core.models import Fund
from lfs.mission.team_analysis.fund_frontier import fund_frontier_from_histories


def test_fund_frontier_audit_identifies_a_real_dominator(monkeypatch):
    funds = [Fund(name=isin, isin=isin) for isin in ("A", "B", "C")]
    values = {
        "A": {"x": 10, "y": 5},
        "B": {"x": 9, "y": 6},
        "C": {"x": 8, "y": 4},
    }

    def fake_comparator(fund, nav):
        return fund, values[fund.isin]

    monkeypatch.setattr(
        "lfs.mission.team_analysis.fund_frontier.fund_comparator_values",
        fake_comparator,
    )

    events = []
    dimensions = (Dimension("x", "up"), Dimension("y", "down"))
    histories = {isin: None for isin in values}
    frontier = fund_frontier_from_histories(
        funds,
        histories,
        dimensions=dimensions,
        on_dominated=lambda loser, dominator: events.append((loser.isin, dominator.isin)),
    )

    assert [fund.isin for fund in frontier] == ["A", "C"]
    assert events == [("B", "A")]


def test_fund_frontier_audit_is_observability_only(monkeypatch):
    funds = [Fund(name=isin, isin=isin) for isin in ("A", "B")]
    values = {
        "A": {"x": 10},
        "B": {"x": 9},
    }

    monkeypatch.setattr(
        "lfs.mission.team_analysis.fund_frontier.fund_comparator_values",
        lambda fund, nav: (fund, values[fund.isin]),
    )

    dimensions = (Dimension("x", "up"),)
    histories = {isin: None for isin in values}
    without_callback = fund_frontier_from_histories(funds, histories, dimensions=dimensions)
    with_callback = fund_frontier_from_histories(
        funds,
        histories,
        dimensions=dimensions,
        on_dominated=lambda loser, dominator: None,
    )

    assert [fund.isin for fund in without_callback] == ["A"]
    assert [fund.isin for fund in with_callback] == ["A"]


def test_audit_uses_same_dominance_pass_including_ties_and_missing_evidence(monkeypatch):
    import core.dominance as core
    import lfs.mission.team_analysis.fund_frontier as gate

    funds = [Fund(name=isin, isin=isin) for isin in ("A", "B", "C", "D", "E")]
    values = {
        "A": {"x": 10, "y": 5},
        "B": {"x": 9, "y": 6},
        "C": {"x": 8, "y": 4},
        "D": {"x": 10, "y": 5},  # Equal evidence: neither A nor D dominates.
        "E": {"x": None, "y": 6},  # Missing evidence cannot establish dominance.
    }
    measured = []
    compared = []
    original = core.dominates

    def measure(fund, nav):
        measured.append(fund.isin)
        return fund, values[fund.isin]

    def compare(a, b, dimensions):
        compared.append((id(a), id(b)))
        return original(a, b, dimensions)

    monkeypatch.setattr(gate, "fund_comparator_values", measure)
    monkeypatch.setattr(core, "dominates", compare)
    dims = (Dimension("x", "up"), Dimension("y", "down"))
    histories = dict.fromkeys(values)

    baseline = gate.fund_frontier_from_histories(funds, histories, dims)
    baseline_comparisons = compared.copy()
    assert measured == list(values)
    measured.clear()
    compared.clear()
    audit = []
    events = []
    observed = gate.fund_frontier_from_histories(
        funds, histories, dims, audit_rows=audit,
        on_dominated=lambda loser, dominator: events.append((loser.isin, dominator.isin)),
    )
    assert [f.isin for f in observed] == [f.isin for f in baseline] == ["A", "C", "D", "E"]
    assert measured == list(values)
    assert compared == baseline_comparisons
    assert len(compared) == len(set(compared))
    assert events == [("B", "A")]
    assert [(r["loser"], r["dominator"], r["dimension"]) for r in audit] == [
        ("B", "A", "x"), ("B", "A", "y"),
    ]
