from pathlib import Path

import pandas as pd
import pytest

import lfs.mission.resilient_pipeline as pipeline
from lfs.mission.global_composition_stage import global_inputs
from lfs.layout import (
    composition_candidates_path,
    global_survivors_path,
)
from lfs.mission.durable_stage_output import write_csv_checkpoint


AS_OF = "2026-08-31"


def _configure(tmp_path: Path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", output)
    monkeypatch.setattr(pipeline, "LOG_PATH", output / "pipeline.log")
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", output / "manifest.json")
    pipeline._RUN_MANIFEST = {"as_of": AS_OF, "stages": {}}
    return output


def _write_global_inputs(output: Path):
    composition_candidates_path(output).parent.mkdir(parents=True, exist_ok=True)
    composition_candidates_path(output).write_text(
        "composition,team\nA|A=1.0,A\n", encoding="utf-8"
    )


def _write_global_checkpoint(output: Path):
    write_csv_checkpoint(
        global_survivors_path(output),
        [{"composition": "A|A=1.0"}],
        stage="global_frontier",
        as_of=AS_OF,
        inputs=global_inputs(pipeline._workspace()),
    )


def test_global_checkpoint_is_loaded_only_when_provenance_matches(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global_inputs(output)
    _write_global_checkpoint(output)

    assert pipeline._load_global_identities() == ["A|A=1.0"]


def test_global_checkpoint_is_rejected_when_upstream_input_changes(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global_inputs(output)
    _write_global_checkpoint(output)

    composition_candidates_path(output).parent.mkdir(parents=True, exist_ok=True)
    composition_candidates_path(output).write_text(
        "composition,team\nA|A=1.0,A\nB|B=1.0,B\n", encoding="utf-8"
    )

    with pytest.raises((ValueError, FileNotFoundError)):
        pipeline._load_global_identities()


def test_global_checkpoint_is_rejected_when_marker_is_missing(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global_inputs(output)
    _write_global_checkpoint(output)
    marker = global_survivors_path(output)
    marker.with_suffix(marker.suffix + ".complete.json").unlink()

    with pytest.raises((ValueError, FileNotFoundError)):
        pipeline._load_global_identities()


def test_global_checkpoint_is_rejected_for_different_as_of(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global_inputs(output)
    _write_global_checkpoint(output)
    write_csv_checkpoint(
        global_survivors_path(output),
        [{"composition": "A|A=1.0"}],
        stage="global_frontier",
        as_of="2027-08-31",
        inputs=global_inputs(pipeline._workspace()),
    )

    with pytest.raises((ValueError, FileNotFoundError)):
        pipeline._load_global_identities()


def test_global_checkpoint_output_mutation_is_detected(tmp_path: Path, monkeypatch):
    output = _configure(tmp_path, monkeypatch)
    _write_global_inputs(output)
    _write_global_checkpoint(output)

    frame = pd.read_csv(global_survivors_path(output))
    frame.loc[0, "composition"] = "MUTATED"
    frame.to_csv(global_survivors_path(output), index=False)

    with pytest.raises((ValueError, FileNotFoundError)):
        pipeline._load_global_identities()
