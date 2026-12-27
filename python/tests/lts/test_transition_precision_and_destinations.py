"""Regression coverage for the executable lot boundary and planned folio ownership."""
import csv
from decimal import Decimal as D
from io import StringIO
from datetime import date

import pytest

from lts.allocation_cascade import build_allocation_cascade, build_folio_directory, export_transition_slices_csv
from lts.execution_playbook import build_execution_playbook
from lts.models import TransitionDisposition
from lts.monthly_investment import build_monthly_investments
from lts.tax_preflight import _redeem_cost
from lts.lots import HoldingLot
from test_lts_allocation_cascade import AS_OF, classify, formation, position, purchase, row


def materialized(plan):
    return list(csv.DictReader(StringIO(export_transition_slices_csv(plan.slices))))


@pytest.mark.parametrize('elss', [False, True])
def test_rounding_preserves_locked_units_and_executable_redemption(elss):
    plan = build_allocation_cascade(
        [position('Amma', 'F1', 'OLD', '2.001', '1000')],
        formation(row('A', 'X', '500.5', '1'), row('B', 'X', '1500.5', '1')),
        transactions=[purchase('Amma', 'F1', 'OLD', '2020-01-01', '1', '1000'),
                      purchase('Amma', 'F1', 'OLD', '2026-09-01', '1.001', '1000')],
        classifications={'OLD': classify('OLD', 'equity', elss)}, as_of=AS_OF,
    )
    assert [s.units for s in plan.slices if s.locked] == [D('.5005'), D('.5005')]
    rows = materialized(plan)
    assert sum(D(r['units']) for r in rows if r['locked'] == 'true') == D('1.001')
    assert sum(D(r['units']) for r in rows) == D('2.001')
    assert sum(D(r['percentage']) for r in rows) == D(100)
    assert sum(r.units_to_redeem for r in build_execution_playbook(rows)) == D('1.000')
    assert all(D(r['market_value']) == D(r['units']) * D(r['nav']) for r in rows)


def test_sub_precision_holding_fails_before_plan_is_returned():
    with pytest.raises(ValueError, match='execution precision'):
        build_allocation_cascade(
            [position('Amma', 'F1', 'OLD', '1.0006', '10000')],
            formation(row('A', 'X', '10006', '1')),
        )


def test_sub_precision_redemption_lines_do_not_create_zero_unit_orders():
    plan = build_allocation_cascade(
        [position('Amma', 'F1', 'OLD', '.001', '100000')],
        formation(row('A', 'X', '40', '1'), row('B', 'Y', '60', '1')),
    )
    rows = materialized(plan)
    assert any(D(r['units']) == 0 for r in rows)
    assert all(D(r['percentage']) == 0 for r in rows if D(r['units']) == 0)
    orders = build_execution_playbook(rows)
    assert len(orders) == 1 and orders[0].units_to_redeem == D('.001')


def test_tax_cost_rejects_even_one_milliunit_above_unlocked_lots():
    lots = tuple(HoldingLot(date.fromisoformat(acquired), D(units), D(units), D(units)*1000, D(1000), 'test')
                 for acquired, units in [('2020-01-01', '1'), ('2026-09-01', '1.001')])
    with pytest.raises(ValueError, match='exceed the unlocked FIFO lots'):
        _redeem_cost(lots, holding_units=D('2.001'), redeemed_units=D('1.001'),
                     as_of=AS_OF, classification=classify('OLD', 'equity', False))


def test_lot_mismatch_is_not_scaled_to_match_position():
    with pytest.raises(ValueError, match='disagree with acquisition lots'):
        build_allocation_cascade(
            [position('Amma', 'F1', 'OLD', '2', '10')], formation(row('A', 'X', '20', '1')),
            transactions=[purchase('Amma', 'F1', 'OLD', '2020-01-01', '1')],
            classifications={'OLD': classify('OLD', 'debt', False)}, as_of=AS_OF,
        )


@pytest.mark.parametrize('retained_purpose', ['A', 'B'])
def test_reinvestment_lump_sum_and_sip_share_compatible_destination(retained_purpose):
    positions = [position('Amma', 'FX', 'X', '100', '1', 'A'),
                 position('Amma', 'FS', 'OLD', '40', '1', 'A')]
    if retained_purpose == 'B':
        target = formation(row('A', 'X', '60', '1'), row('B', 'X', '100', '1'))
        commitments = {'A': D(100), 'B': D(0)}
    else:
        target = formation(row('A', 'X', '160', '1'))
        commitments = {'A': D(100)}
    plan = build_allocation_cascade(positions, target, additional_capital=D(20))
    monthly = build_monthly_investments(target, commitments, plan.slices,
                                       build_folio_directory(positions), plan.additional_investments)
    retained = [s for s in plan.slices if s.disposition is TransitionDisposition.RETAIN]
    assert {s.purpose for s in retained} == {retained_purpose}
    assert {s.target_folio for s in retained} == {'FX'}
    redeemed = [s for s in plan.slices if s.disposition is TransitionDisposition.REDEEM]
    expected = 'FX' if retained_purpose == 'A' else 'NEW_FOLIO_Amma_A_X'
    assert {(s.target_folio, s.target_slice) for s in redeemed} == {(expected, 'slice-1')}
    for funding in (plan.additional_investments, monthly):
        assert {(r.folio, r.slice) for r in funding if r.investor == 'Amma'} == {(expected, 'slice-1')}
    assert sum(r.amount for r in plan.additional_investments) == D(20)
    assert sum(r.amount for r in monthly) == D(100)
