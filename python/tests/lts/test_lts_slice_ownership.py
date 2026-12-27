from decimal import Decimal

import pytest

from lps.positions import Position, PositionId
from lts.allocation_cascade import build_allocation_cascade
from lts.models import FormationIntentRow, TargetFormation, TransitionDisposition
from lts.position_bridge import LtsPositionId, bridge_positions

D = Decimal


def split_positions():
    return [
        Position(PositionId("Amma", "F1", "INF001", "slice-1"), D("6.123"), D("100"),
                 D("612.3"), "Edu_A"),
        Position(PositionId("Amma", "F1", "INF001", "slice-2"), D("3.877"), D("100"),
                 D("387.7"), "Retirement"),
    ]


def test_established_slices_preserve_their_own_units_and_values():
    source = split_positions()
    projected = bridge_positions(source)
    assert [row.id for row in projected] == [
        LtsPositionId("Amma", "F1", "INF001", "Slice-1"),
        LtsPositionId("Amma", "F1", "INF001", "slice-2"),
    ]
    assert [(p.units, p.nav, p.market_value, p.purpose) for p in projected] == [
        (p.units, p.nav, p.market_value, p.purpose) for p in source
    ]
    assert sum(p.units for p in projected) == D(10)
    assert sum(p.market_value for p in projected) == D(1000)


def test_cascade_uses_one_physical_holding_for_distinct_established_slices():
    source = split_positions()
    formation = TargetFormation(rows=(
        FormationIntentRow(purpose="Edu_A", isin="INF001", target_capital=D("612.3"), target_weight=D(1)),
        FormationIntentRow(purpose="Retirement", isin="INF001", target_capital=D("387.7"), target_weight=D(1)),
    ))
    plan = build_allocation_cascade(bridge_positions(source), formation, existing_positions=source)
    assert {s.purpose: s.units for s in plan.slices} == {"Edu_A": D("6.123"), "Retirement": D("3.877")}
    assert sum(s.market_value for s in plan.slices) == D(1000)
    assert sum(s.percentage for s in plan.materialized_slices) == D(100)
    assert all(s.disposition == TransitionDisposition.RETAIN for s in plan.slices)


def test_bridge_rejects_duplicate_slice_identity():
    source = split_positions()
    with pytest.raises(ValueError, match="Duplicate LTS Position identity"):
        bridge_positions([source[0], source[0]])


def test_bridge_rejects_duplicate_primary_slice_under_legacy_spelling():
    source = split_positions()[0]
    alternate = Position(PositionId("Amma", "F1", "INF001", "Slice-1"),
                         source.units, source.nav, source.market_value, source.purpose)
    with pytest.raises(ValueError, match="Duplicate LTS Position identity"):
        bridge_positions([source, alternate])
