"""Only admitted histories enter analytics; all scope decisions remain bound."""

import pandas as pd
import pytest

from lfs.mission.analytical_inputs import (
    analytical_inputs, load_analytical_scope, validate_analytical_inputs,
)
from lfs.mission.pipeline_inputs import load_fund_histories
from lps.nav_evidence import NavEvidenceStore

T = '2026-09-06'
HEADER = 'isin,asset_class,is_elss,formation_eligible\n'


def test_excluded_unheld_fund_needs_no_nav_but_eligibility_and_classification_are_bound(tmp_path):
    scope = tmp_path / 'funds_in_scope.csv'
    nav = tmp_path / 'nav'
    nav.mkdir()
    NavEvidenceStore(nav / 'X.json').create(isin='X', scheme_code=1, source='synthetic',
        retrieved_at='2026-09-06T00:00:00+05:30',
        nav=pd.DataFrame({'date': ['2026-09-01', T], 'nav': [99.0, 100.0]}))
    original = HEADER + 'X,equity,no,yes\nZ,debt,no,no\n'
    scope.write_text(original)
    rows, funds = load_analytical_scope(scope)
    assert {r['isin'] for r in rows} == {'X', 'Z'}
    assert [fund.isin for fund in funds] == ['X']
    histories = load_fund_histories(funds, nav_dir=nav, as_of=pd.Timestamp(T))
    evidence = analytical_inputs(histories, as_of=T, scope_rows=rows)
    assert set(evidence['nav_sha256_by_isin']) == {'X'}
    assert not (nav / 'Z.json').exists()
    validate_analytical_inputs(evidence, as_of=T, scope_path=scope, nav_dir=nav)
    # The excluded NAV is not an analytical source. The classification still is.
    for changed in [original.replace('Z,debt,no,no', 'Z,equity,no,no'),
                    original.replace('Z,debt,no,no', 'Z,debt,no,yes')]:
        scope.write_text(changed)
        with pytest.raises(ValueError, match='Analytical inputs changed'):
            validate_analytical_inputs(evidence, as_of=T, scope_path=scope, nav_dir=nav)
    scope.write_text(original)
    with pytest.raises(ValueError, match='Missing complete analytical input provenance'):
        validate_analytical_inputs(dict(evidence, contract_version=2), as_of=T, scope_path=scope, nav_dir=nav)
    # Excluded history must not be accidentally admitted by a caller.
    with pytest.raises(ValueError, match='analytical NAV coverage differ'):
        analytical_inputs(dict(histories, Z=histories['X']), as_of=T, scope_rows=rows)
