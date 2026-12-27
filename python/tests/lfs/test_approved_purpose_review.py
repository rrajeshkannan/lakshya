"""The approved review is durable evidence, not another source of funding."""
import json
import shutil

import pytest

from core.hashing import sha256_file
from lfs.purpose_staging import staging
from lfs.purpose_staging.review_surface import write_review_delta
from test_review_runner_workflow import AS_OF, _fixture, _rows, _run


def test_only_commit_publishes_review_from_validated_sources(tmp_path):
    data, directory = _fixture(tmp_path)
    report = data / "lfs" / "approved_purpose_review.csv"
    positions = (data / "lps" / "positions.csv").read_bytes()
    final = (data / "lfs" / "purpose_summaries.csv").read_bytes()
    for name in ("A", "B"):
        checkpoint = tmp_path / "output" / "goals" / name / f"achievability_{name}.csv"
        checkpoint.write_text(checkpoint.read_text().replace("observed_upper_return", "comparison_horizon_years,observed_upper_return").replace(",0.10", ",9,0.10"))
    _run(data, "init")
    assert not report.exists()
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,80,5,,\n")
    _run(data, "turn", "--input", str(template))
    with pytest.raises(ValueError, match="common-pool"):
        _run(data, "commit")
    assert not report.exists()
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nB,,,100,100\n")
    _run(data, "turn", "--input", str(template), "--additional-capital", "30", "--additional-monthly-sip", "2")
    # The generated view is not the source of the approved report.
    (directory / "purpose_review_latest.csv").write_text("not authoritative\n")
    _run(data, "commit")
    approved = _rows(report)
    a, b = approved["A"], approved["B"]
    assert a["as_of"] == b["as_of"] == AS_OF
    assert a["desired_amount_inr"] == "1800.00"
    assert (a["observed_capital_inr"], a["approved_capital_inr"], a["capital_change_inr"]) == ("100.00", "80.00", "-20.00")
    assert (b["observed_capital_inr"], b["approved_capital_inr"], b["capital_change_inr"]) == ("200.00", "250.00", "50.00")
    assert (a["monthly_sip_before_inr"], a["approved_monthly_sip_inr"], a["monthly_sip_change_inr"]) == ("10.00", "5.00", "-5.00")
    assert b["approved_monthly_sip_inr"] == "17.00"
    assert a["observed_upper_return_pct"] == "10.000000"
    assert a["comparison_horizon_years"] == "9"
    assert float(a["required_return_before_pct"]) < float(a["required_return_approved_pct"])
    assert float(b["required_return_before_pct"]) > float(b["required_return_approved_pct"])
    assert a["selected_formation"] == "X:100%"
    payload = json.loads((data / "lfs" / "reviewed_capital.json").read_text())
    assert payload["status"] == "COMMITTED"
    assert payload["approved_purpose_review_sha256"] == sha256_file(report)
    assert (data / "lps" / "positions.csv").read_bytes() == positions
    assert (data / "lfs" / "purpose_summaries.csv").read_bytes() == final
    saved = report.read_bytes()
    shutil.rmtree(tmp_path / "output")
    assert report.read_bytes() == saved


def test_report_write_failure_does_not_commit_funding(tmp_path, monkeypatch):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    original = (data / "lfs" / "purpose.csv").read_bytes()
    real_write = staging._atomic_write

    def fail_report(path, content):
        if path.name == "approved_purpose_review.csv":
            raise OSError("simulated report write failure")
        return real_write(path, content)

    monkeypatch.setattr(staging, "_atomic_write", fail_report)
    with pytest.raises(OSError, match="simulated report write failure"):
        _run(data, "commit")
    assert (data / "lfs" / "purpose.csv").read_bytes() == original
    assert json.loads((data / "lfs" / "reviewed_capital.json").read_text())["status"] == "PREPARING"
    assert json.loads((directory / "staging_state.json").read_text())["status"] == "STAGING"


def test_delta_can_compare_a_previous_snapshot_with_old_view_columns(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    latest = directory / "purpose_review_latest.csv"
    prior = list(_rows(latest).values())
    for row in prior:
        row["current_corpus"] = row.pop("staged_capital")
    dest = tmp_path / "delta.csv"
    write_review_delta(latest, dest, previous=prior)
    assert _rows(dest)["A"]["previous_capital"] == "100.00"
    assert _rows(dest)["A"]["required_return_change_pp"] == "0.0000000000"
