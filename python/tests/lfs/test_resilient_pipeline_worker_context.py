from pathlib import Path

import lfs.mission.resilient_pipeline as pipeline
from lfs.mission import pipeline_workspace


def test_write_rows_uses_explicit_worker_as_of_without_manifest(tmp_path: Path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(pipeline, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", output)
    monkeypatch.setattr(pipeline, "LOG_PATH", output / "trajectory_pipeline.log")
    pipeline._RUN_MANIFEST = None

    captured = {}

    def fake_write_csv_checkpoint(path, rows, *, stage, as_of, inputs):
        captured.update(path=path, rows=rows, stage=stage, as_of=as_of, inputs=inputs)
        return len(rows)

    monkeypatch.setattr(pipeline_workspace, "write_csv_checkpoint", fake_write_csv_checkpoint)

    count = pipeline._workspace().write_rows(
        output / "mission.csv",
        [{"composition": "A|A=1.0"}],
        stage="mission",
        inputs={"source": "global"},
        as_of="2026-08-31",
    )

    assert count == 1
    assert captured["stage"] == "mission"
    assert captured["as_of"] == "2026-08-31"
    assert captured["inputs"] == {"source": "global"}


def test_spawned_purpose_workers_use_explicit_workspace(tmp_path):
    """Workers need neither imported runner paths nor its in-memory manifest."""
    import json
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    import pandas as pd

    from core.hashing import sha256_file
    from core.models import Fund
    from lfs.layout import global_survivors_path, trajectory_observations_dir
    from lfs.mission.durable_stage_output import write_csv_checkpoint
    from lfs.mission.mission_purpose_worker import run_mission_purpose
    from lfs.mission.mission_stage import mission_checkpoint_valid
    from lfs.mission.models import Purpose
    from lfs.mission.team_analysis.analyze_composition import analyze_composition
    from lfs.mission.team_analysis.composition import Composition, composition_identity
    from lfs.mission.team_analysis.composition_fingerprint_store import persist_fingerprint
    from lfs.mission.team_analysis.team import Team
    from lfs.mission.trajectory_purpose_worker import observe_purpose
    from lfs.mission.trajectory_stage import trajectory_checkpoint_valid

    as_of = "2026-08-31"
    output = tmp_path / "custom-output"
    fingerprints = tmp_path / "custom-evidence"
    intent = tmp_path / "custom-purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nRetirement,,,0\n")
    workspace = pipeline_workspace.FormationWorkspace(
        project_root=tmp_path,
        output_dir=output,
        fingerprint_dir=fingerprints,
        checkpoint_index_path=fingerprints / ".checkpoint_index.json",
        log_path=tmp_path / "custom-forensic.log",
        manifest_path=tmp_path / "custom-manifest.json",
        purpose_intent_path=intent,
    )
    workspace.manifest_path.write_text(json.dumps({
        "as_of": as_of,
        "purpose_inputs": {
            "as_of": as_of,
            "contract_version": 3,
            "purpose_intent_sha256": sha256_file(intent),
            "capital_by_purpose": {"Retirement": "1000"},
            "source_hashes": {"fixture": "1"},
        },
    }))
    fund = Fund(name="Synthetic Fund", isin="X", category="Test")
    composition = Composition(team=Team(members=(fund,)), weights={"X": 1.0})
    dates = pd.date_range("2013-01-31", as_of, freq="ME")
    history = pd.DataFrame({
        "date": dates,
        "nav": [100 * 1.01 ** i * (0.92 if i % 4 == 0 else 1.0)
                for i in range(len(dates))],
    })
    persist_fingerprint(analyze_composition(composition, {"X": history}), fingerprints)
    identity = composition_identity(composition)
    write_csv_checkpoint(
        global_survivors_path(output), [{"composition": identity}],
        stage="global_frontier", as_of=as_of, inputs={"fixture": "1"},
    )
    purpose = Purpose(name="Retirement", capital=1000)
    manifest_before = workspace.manifest_path.read_bytes()

    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as executor:
        result = executor.submit(
            run_mission_purpose, purpose, [identity], {"X": fund}, as_of, workspace,
        ).result(timeout=60)
        assert result == ("Retirement", 1, 1, 1)
        result = executor.submit(
            observe_purpose, purpose, [identity], {"X": fund}, as_of, workspace,
        ).result(timeout=60)
        assert result[0] == 1
        assert result[1] > 0

    assert mission_checkpoint_valid(
        purpose, output_dir=output, as_of=as_of,
        purpose_inputs_sha256=workspace.purpose_inputs_sha256,
    )
    assert trajectory_checkpoint_valid(purpose, output_dir=output, as_of=as_of)
    assert (trajectory_observations_dir(output) / "Retirement.csv").is_file()
    assert "TRAJECTORY_PURPOSE_COMPLETE" in workspace.log_path.read_text()
    assert workspace.manifest_path.read_bytes() == manifest_before
