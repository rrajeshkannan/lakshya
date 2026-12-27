"""Exercise eligibility and scope completeness through the real annual runners."""
from decimal import Decimal as D

from test_annual_lifecycle import AS_OF, book, cli, formation, payload, rows, seed

HEADER = 'isin,asset_class,is_elss,formation_eligible\n'


def test_exclusion_skips_analysis_but_preserves_capital_and_redemption(tmp_path):
    root = tmp_path / 'eligibility'
    seed(root)
    data = root / 'data'
    scope = data / 'lps' / 'funds_in_scope.csv'
    manifest = data / 'lfs' / 'manifest.json'
    ledger = data / 'lps' / 'transactions.csv'
    positions = data / 'lps' / 'positions.csv'
    before = (ledger.read_bytes(), positions.read_bytes())
    # Omit a held fund: fail before any expensive Formation work or publication.
    missing = HEADER + 'X,equity,no,yes\n'
    scope.write_text(missing)
    cli(root, 'lfs.runner', '--as-of', AS_OF, '--workers', '1',
        error='Fund scope is missing active position ISINs: Y')
    assert not manifest.exists()
    assert not list((root / 'output').rglob('analytical_inputs.json'))
    # Include excluded held debt and an excluded unheld fund with no NAV file.
    complete = missing + 'Y,debt,no,no\nZ,equity,no,no\n'
    scope.write_text(complete)
    output = formation(root)
    assert '1 Formation-eligible; 2 excluded; active holdings covered' in output
    analytical = payload(manifest)['analytical_inputs']
    assert set(analytical['nav_sha256_by_isin']) == {'X'}
    assert not (data / 'nav' / 'Z.json').exists()
    assert {k: D(v) for k, v in payload(manifest)['purpose_inputs']['capital_by_purpose'].items()} == {
        'Education': D(10000), 'Retirement': D(10000),
    }
    assert all(r['primary_winner'] in ('X|X=1.0', 'X|X=1.0000')
               for r in rows(data / 'lfs' / 'purpose_summaries.csv'))
    # A valid NAV exists for Y, but changing eligibility still invalidates the plan.
    scope.write_text(complete.replace('Y,debt,no,no', 'Y,debt,no,yes'))
    cli(root, 'lfs.review_runner', 'init', '--as-of', AS_OF, error='Analytical inputs changed')
    scope.write_text(complete)
    cli(root, 'lfs.review_runner', 'init', '--as-of', AS_OF)
    cli(root, 'lfs.review_runner', 'commit', '--as-of', AS_OF)
    scope.write_text(missing)
    cli(root, 'lts.runner', '--as-of', AS_OF, error='Fund scope is missing active position ISINs: Y')
    scope.write_text(complete)
    cli(root, 'lts.runner', '--as-of', AS_OF)
    slices = rows(data / 'lts' / 'materialized_transition_slices.csv')
    assert {r['target_isin'] for r in slices} == {'X'}
    assert sum(D(r['units']) for r in slices if r['current_isin'] == 'Y' and r['disposition'] == 'REDEEM') == D(100)
    tax = (data / 'lts' / 'tax_preflight_report.txt').read_text()
    assert 'REVIEW_REQUIRED: debt/other tax is not estimated.' in tax
    assert 'TOTAL CONDITIONAL EQUITY TAX ESTIMATE: ₹0.00' in tax
    assert payload(data / 'lts' / 'manifest.json')['lot_locks_applied']
    assert (ledger.read_bytes(), positions.read_bytes()) == before
    book(root)
