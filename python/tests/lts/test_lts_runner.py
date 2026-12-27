from datetime import date
from decimal import Decimal

import pytest

from lfs.purpose_staging.staging import initialize_staging, commit_staging
from lts.models import TransitionDisposition
from lts.runner import persist_lts_artifacts, run_lts_transition, _parser


AS_OF = "2026-09-06"
PURPOSES = """name,due,desired,monthly_plan
Retirement,2039-04-12,10000000,50000
Edu_A,2028-04-01,4300000,25000
"""

POSITIONS = """investor,folio,isin,units,nav,market_value,purpose
Amma,F1,AAA,10,60,600,Retirement
Appanna,F2,BBB,5,200,1000,Retirement
Amma,F3,CCC,20,100,2000,Edu_A
"""

SUMMARIES = (
    "as_of,purpose,primary_winner\n"
    '2026-09-06,Retirement,"AAA,BBB|AAA=0.6000,BBB=0.4000"\n'
    "2026-09-06,Edu_A,CCC|CCC=1.0000\n"
)


def prepare_reviewed_book(tmp_path, *, position_text=POSITIONS, summary_text=SUMMARIES):
    """Commit a synthetic no-change review through the real staging contract."""
    data = tmp_path / "data"
    lfs, lps = data / "lfs", data / "lps"
    lfs.mkdir(parents=True)
    lps.mkdir()
    purposes = lfs / "purpose.csv"
    positions = lps / "positions.csv"
    summaries = lfs / "purpose_summaries.csv"
    purposes.write_text(PURPOSES, encoding="utf-8")
    positions.write_text(position_text, encoding="utf-8")
    summaries.write_text(summary_text, encoding="utf-8")
    initialize_staging(AS_OF, data_dir=data)
    commit_staging(AS_OF, data_dir=data)
    return dict(
        purposes_path=purposes,
        positions_path=positions,
        purpose_summaries_path=summaries,
        fund_scope_path=lps / "absent-scope.csv",
        transactions_path=lps / "absent-transactions.csv",
    )


def test_runner_composes_the_cascade(tmp_path):
    args = prepare_reviewed_book(tmp_path)
    result = run_lts_transition(**args)

    assert result.lot_locks_applied is False
    assert result.current_input.diagnostics.total_records == 3
    assert result.current_input.diagnostics.active_records == 3
    assert result.current_input.diagnostics.inactive_records == 0
    assert sum(item.market_value for item in result.cascade.slices) == Decimal("3600")
    assert {item.disposition for item in result.cascade.slices} <= {
        TransitionDisposition.RETAIN,
        TransitionDisposition.REDEEM,
    }
    assert result.as_of == date.fromisoformat(AS_OF)
    assert result.reviewed_capital_sha256
    assert sum(item.amount for item in result.monthly_investments) == Decimal("75000")


def test_runner_excludes_zero_unit_inactive_records(tmp_path):
    args = prepare_reviewed_book(tmp_path, position_text=POSITIONS.replace(
        "Amma,F3,CCC,20,100,2000,Edu_A",
        "Amma,F3,CCC,20,100,2000,Edu_A\nAmma,F4,DDD,0,,,",
    ))

    result = run_lts_transition(**args)

    assert result.current_input.diagnostics.total_records == 4
    assert result.current_input.diagnostics.active_records == 3
    assert result.current_input.diagnostics.inactive_records == 1
    assert [position.id.isin for position in result.positions] == ["AAA", "BBB", "CCC"]


def test_runner_rejects_unattributed_positions(tmp_path):
    args = prepare_reviewed_book(tmp_path)
    args["positions_path"].write_text(
        POSITIONS.replace("Amma,F3,CCC,20,100,2000,Edu_A", "Amma,F3,CCC,20,100,2000,"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="no Purpose attribution"):
        run_lts_transition(**args)


def test_persist_writes_only_active_artifacts(tmp_path):
    args = prepare_reviewed_book(tmp_path)
    result = run_lts_transition(**args, as_of=date.fromisoformat(AS_OF))

    output = tmp_path / "lts"
    written = persist_lts_artifacts(result, as_of=AS_OF, lts_root=output)
    names = {path.name for path in output.iterdir()}
    assert names == {
        "materialized_transition_slices.csv",
        "cascade_review.csv",
        "execution_playbook.csv",
        "monthly_sip_plan.csv",
        "manifest.json",
    }
    assert "tax_preflight_report" not in written
    assert "purpose_reports.csv" not in names
    assert "transition_mappings.csv" not in names
    assert "holding_availability.csv" not in names
    assert "holding_availability_summary.csv" not in names


def test_retired_cli_option_is_rejected():
    parser = _parser()
    assert "--legacy-current-capital" not in parser.format_help()
    with pytest.raises(SystemExit) as error:
        parser.parse_args(["--legacy-current-capital"])
    assert error.value.code == 2
