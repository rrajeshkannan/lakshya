"""Regression coverage for Formation and Purpose Staging boundaries."""
from datetime import date
from decimal import Decimal as D
import json

import pytest

from lfs.mission.purpose_loader import load_purposes
from lfs.mission.models import Purpose
from lfs.mission.achievability import required_annual_return
from lfs.purpose_staging.staging import initialize_staging, commit_staging
from test_zero_position_purpose import fixture as zero_fixture, AS_OF
from test_review_runner_workflow import _fixture, _run, _rows


def test_blank_monthly_plan_cannot_disable_finite_target_gate(tmp_path):
    intent = tmp_path / "purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,2036-09-06,10000,\n")
    with pytest.raises(ValueError, match="monthly_plan.*A"):
        load_purposes(date.fromisoformat(AS_OF), purposes_path=intent, observed_capital={"A": D(100)})


def test_target_gate_is_independent_of_omitted_contribution_in_domain_model():
    purpose = Purpose(name="A", capital=100, desired_target=10000, horizon_years=10)
    assert purpose.has_achievability
    assert required_annual_return(purpose) > 0


@pytest.mark.parametrize("empty", [False, True])
def test_unchanged_review_can_commit_with_zero_position_purposes(tmp_path, empty):
    data, args = zero_fixture(tmp_path, empty=empty)
    before = args["positions_path"].read_bytes()
    initialize_staging(AS_OF, data_dir=data)
    commit_staging(AS_OF, data_dir=data)
    committed = json.loads((data/"lfs"/"reviewed_capital.json").read_text())
    assert {name: D(value) for name, value in committed["target_capital"].items()} == {
        "A": D(0 if empty else 100), "B": D(0),
    }
    assert args["positions_path"].read_bytes() == before


def test_unfunded_intermediate_turn_and_refunding_through_review_runner(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,0,0,,\n")
    _run(data, "turn", "--input", str(template))
    result = _rows(directory / "purpose_review_latest.csv")["A"]
    assert result["achievability_status"] == "unfunded"
    assert result["required_annual_return"] == ""
    assert _rows(directory / "achievability_latest.csv")["A"]["status"] == "unfunded"
    assert _rows(directory / "purpose_review_delta_latest.csv")["A"]["change_in_required_return"] == "not_comparable"
    with pytest.raises(ValueError, match="common-pool balances"):
        _run(data, "commit")
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    result = _rows(directory / "purpose_review_latest.csv")["A"]
    assert result["achievability_status"] != "unfunded"
    assert result["required_annual_return"]
    _run(data, "commit")


def test_positive_unfunded_target_cannot_be_committed_even_with_empty_pools(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,0,0,,\nB,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    intent = data / "lfs" / "purpose.csv"
    before = intent.read_bytes()
    with pytest.raises(ValueError, match="positive target.*no.*funding"):
        _run(data, "commit")
    assert intent.read_bytes() == before
    assert not (data / "lfs" / "reviewed_capital.json").exists()
