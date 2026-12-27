from pathlib import Path

from core.hashing import sha256_file
import pandas as pd

import lfs.mission.resilient_pipeline as pipeline
from lfs.mission.global_composition_stage import global_inputs
from lfs.mission.survivor_trajectory_experiment import TRAJECTORY_CONTRACT_VERSION
from lfs.mission.trajectory_stage import trajectory_checkpoint_valid
from lfs.layout import (
    achievability_path,
    composition_candidates_path,
    global_survivors_path,
    mission_survivors_path,
    trajectory_observations_dir,
)
from lfs.mission.durable_stage_output import write_csv_checkpoint


AS_OF = "2026-08-31"


def _configure(tmp_path: Path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", output)
    monkeypatch.setattr(pipeline, "LOG_PATH", output / "pipeline.log")
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", output / "manifest.json")
    monkeypatch.setattr(pipeline, "FINGERPRINT_DIR", tmp_path / "fingerprints")
    purposes = tmp_path / "purposes.csv"
    purposes.write_text("name,due,desired,monthly_plan\nEdu_B,2031-01-01,5500000,40000\n", encoding="utf-8")
    monkeypatch.setattr(pipeline, "PURPOSES_PATH", purposes)
    monkeypatch.setattr(pipeline, "_RUN_MANIFEST", {
        "as_of": AS_OF, "stages": {},
        "purpose_inputs": {
            "contract_version": 3, "as_of": AS_OF,
            "purpose_intent_sha256": sha256_file(purposes),
            "capital_by_purpose": {"Edu_B": "1000"},
            "source_hashes": {"fixture": "1"},
        },
    })
    pipeline._write_manifest()
    return output


def _write_global(output: Path):
    candidates = composition_candidates_path(output)
    candidates.parent.mkdir(parents=True, exist_ok=True)
    candidates.write_text("composition,team\nA|A=1.0,A\n", encoding="utf-8")
    write_csv_checkpoint(
        global_survivors_path(output),
        [{"composition": "A|A=1.0"}],
        stage="global_frontier",
        as_of=AS_OF,
        inputs=global_inputs(pipeline._workspace()),
    )


def _write_mission(output: Path):
    purpose_inputs = pipeline._purpose_inputs_sha256(AS_OF)
    achievability = achievability_path(output, "Edu_B")
    write_csv_checkpoint(
        achievability,
        [{"composition": "A|A=1.0", "status": "WITHIN_OBSERVED_TERRAIN"}],
        stage="mission_achievability",
        as_of=AS_OF,
        inputs={
            "global_survivors_sha256": sha256_file(global_survivors_path(output)),
            "global_checkpoint_stage": "global_frontier",
            "purpose_inputs_sha256": purpose_inputs,
        },
    )
    write_csv_checkpoint(
        mission_survivors_path(output, "Edu_B"),
        [{"composition": "A|A=1.0"}],
        stage="mission",
        as_of=AS_OF,
        inputs={
            "achievability_sha256": sha256_file(achievability),
            "purpose_inputs_sha256": purpose_inputs,
        },
    )


def _write_trajectory_checkpoints(output: Path):
    mission = mission_survivors_path(output, "Edu_B")
    observations = trajectory_observations_dir(output)
    trajectory = observations / "Edu_B.csv"
    coverage = observations / "Edu_B_coverage.csv"
    inputs = {
        "mission_sha256": sha256_file(mission),
        "trajectory_contract_version": str(TRAJECTORY_CONTRACT_VERSION),
    }
    write_csv_checkpoint(
        trajectory,
        [{"composition": "A|A=1.0", "date": "2026-08-31", "nav": 100.0}],
        stage="trajectory",
        as_of=AS_OF,
        inputs=inputs,
    )
    write_csv_checkpoint(
        coverage,
        [{
            "composition": "A|A=1.0",
            "purpose_horizon_years": 4,
            "nominal_trajectory_horizon_years": 3,
            "trajectory_horizon_years": 3,
            "status": "observed",
        }],
        stage="trajectory_coverage",
        as_of=AS_OF,
        inputs=inputs,
    )


def test_valid_mission_checkpoint_is_reusable(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)

    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    assert pipeline._mission_checkpoint_valid(purpose)


def test_mission_checkpoint_becomes_stale_when_global_changes(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)

    global_survivors_path(output).write_text(
        "composition\nMUTATED\n", encoding="utf-8"
    )
    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    assert not pipeline._mission_checkpoint_valid(purpose)


def test_valid_trajectory_checkpoint_is_reusable(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    _write_trajectory_checkpoints(output)

    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    assert trajectory_checkpoint_valid(purpose, output_dir=output, as_of=AS_OF)


def test_trajectory_becomes_stale_when_mission_changes(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    _write_trajectory_checkpoints(output)
    mission = mission_survivors_path(output, "Edu_B")

    frame = pd.read_csv(mission)
    frame.loc[0, "composition"] = "B|B=1.0"
    frame.to_csv(mission, index=False)

    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    assert not trajectory_checkpoint_valid(purpose, output_dir=output, as_of=AS_OF)


def test_trajectory_checkpoint_missing_marker_is_not_reusable(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    trajectory = trajectory_observations_dir(output) / "Edu_B.csv"
    _write_trajectory_checkpoints(output)
    trajectory.with_suffix(trajectory.suffix + ".complete.json").unlink()

    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    assert not trajectory_checkpoint_valid(purpose, output_dir=output, as_of=AS_OF)



def test_manifest_progress_does_not_change_purpose_input_digest(tmp_path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    before = pipeline._purpose_inputs_sha256(AS_OF)
    pipeline._RUN_MANIFEST["stages"]["mission"] = {"status": "running"}
    pipeline._RUN_MANIFEST["run_id"] = "another-run"
    pipeline._write_manifest()
    assert pipeline._purpose_inputs_sha256(AS_OF) == before
    # A spawned worker has no inherited in-memory run state.
    monkeypatch.setattr(pipeline, "_RUN_MANIFEST", None)
    assert pipeline._purpose_inputs_sha256(AS_OF) == before


def test_changed_capital_invalidates_mission_not_global(tmp_path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    global_before = global_survivors_path(output).read_bytes()
    assert pipeline._mission_checkpoint_valid(purpose)
    pipeline._RUN_MANIFEST["purpose_inputs"]["capital_by_purpose"]["Edu_B"] = "1001"
    pipeline._write_manifest()
    assert not pipeline._mission_checkpoint_valid(purpose)
    assert global_survivors_path(output).read_bytes() == global_before


def test_trajectory_job_uses_same_manifest_digest_without_position_snapshot(tmp_path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    jobs = pipeline._prepare_trajectory_jobs([purpose])
    assert jobs == [(purpose, ["A|A=1.0"])]
    assert not list(output.rglob("*_as_of_*.csv"))



def test_stale_mission_checkpoint_blocks_trajectory_even_if_trajectory_bytes_match(tmp_path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global(output)
    _write_mission(output)
    _write_trajectory_checkpoints(output)
    purpose = pipeline.Purpose(name="Edu_B", horizon_years=4, capital=0.0)
    pipeline._RUN_MANIFEST["purpose_inputs"]["source_hashes"]["fixture"] = "changed"
    pipeline._write_manifest()
    assert trajectory_checkpoint_valid(purpose, output_dir=output, as_of=AS_OF)
    assert pipeline._prepare_trajectory_jobs([purpose]) == []


def test_changed_intent_is_not_relabelled_as_prepared_inputs(tmp_path, monkeypatch):
    import pytest
    _configure(tmp_path, monkeypatch)
    pipeline.PURPOSES_PATH.write_text("name,due,desired,monthly_plan\nEdu_B,2031-01-01,6000000,40000\n")
    with pytest.raises(ValueError, match="Purpose intent changed"):
        pipeline._purpose_inputs_sha256(AS_OF)
