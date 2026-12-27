"""Explicit human admission is distinct from the complete factual scope."""
import pytest

from lps.funds_in_scope import load_fund_scope_rows, load_funds_in_scope
from lts.runner import _scope_classifications

HEADER = 'isin,asset_class,is_elss,formation_eligible\n'


@pytest.mark.parametrize('value', ['', 'maybe', '0'])
def test_eligibility_must_be_explicit_yes_or_no(tmp_path, value):
    scope = tmp_path / 'funds_in_scope.csv'
    scope.write_text(HEADER + f'X,equity,no,{value}\n')
    with pytest.raises(ValueError, match='formation_eligible as yes or no for ISIN X'):
        load_fund_scope_rows(scope)


def test_legacy_scope_requires_explicit_migration(tmp_path):
    scope = tmp_path / 'funds_in_scope.csv'
    scope.write_text('isin,asset_class,is_elss\nX,equity,no\n')
    with pytest.raises(ValueError, match='missing columns.*formation_eligible'):
        load_fund_scope_rows(scope)


def test_empty_formation_universe_is_not_an_implicit_admission(tmp_path):
    scope = tmp_path / 'funds_in_scope.csv'
    scope.write_text(HEADER + 'X,equity,no,no\n')
    assert load_fund_scope_rows(scope)[0]['formation_eligible'] == 'no'
    with pytest.raises(ValueError, match='no Formation-eligible funds'):
        load_funds_in_scope(scope)


def test_excluded_funds_keep_all_classifications_and_lts_checks_complete_scope(tmp_path):
    scope = tmp_path / 'funds_in_scope.csv'
    scope.write_text(HEADER + 'X,equity,no,YES\nY,equity,yes,NO\nZ,debt,no,no\n')
    assert [fund.isin for fund in load_funds_in_scope(scope)] == ['X']
    classifications = _scope_classifications(scope, {'Y', 'Z'}, positions_path=tmp_path / 'positions.csv')
    assert classifications['Y'].asset_class == 'equity' and classifications['Y'].is_elss
    assert classifications['Z'].asset_class == 'debt' and not classifications['Z'].is_elss
    with pytest.raises(ValueError, match='Fund scope is missing active position ISINs: MISSING'):
        _scope_classifications(scope, {'X', 'MISSING'}, positions_path=tmp_path / 'positions.csv')
