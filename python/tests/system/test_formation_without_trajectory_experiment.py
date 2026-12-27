"""The annual hand-off must depend on MISSION, never on retired observations."""
from test_annual_lifecycle import AS_OF, HEADER, cli, formation, payload, rows, seed


def test_full_and_resumed_formation_feed_staging_and_lts_without_experiment(tmp_path):
    root = tmp_path / "annual"
    seed(root)
    data = root / "data"
    output = root / "output"
    intent = data / "lfs/purpose.csv"
    intent.write_text(intent.read_text() + "Reserve,,,0\n")
    legacy = output / "stages/trajectory_observations"
    manifest = data / "lfs/manifest.json"
    progress = output / ".runtime/formation_run.json"

    formation(root)
    assert not legacy.exists()
    assert "trajectory" not in payload(progress)["stages"]
    summaries = data / "lfs/purpose_summaries.csv"
    assert {r["purpose"] for r in rows(summaries)} == {"Education", "Retirement", "Reserve"}
    finite = rows(output / "goals/Education/achievability_Education.csv")[0]
    open_ended = rows(output / "goals/Reserve/achievability_Reserve.csv")[0]
    assert finite["status"] == "within_observed_terrain"
    assert float(finite["required_annual_return"]) <= float(finite["observed_upper_return"])
    assert finite["comparison_horizon_years"] == "10"
    assert open_ended["status"] == "not_applicable"
    assert open_ended["comparison_horizon_years"] == "7"

    evidence = {p: p.read_bytes() for p in (
        summaries,
        *output.glob("goals/*/achievability_*.csv"),
        *output.glob("stages/mission_survivors_*.csv"),
        *output.glob("goals/*/final_*_summary.csv"),
    )}
    durable = manifest.read_bytes()
    publication = payload(manifest)["final_publication"]
    assert set(payload(manifest)) == {"as_of", "purpose_inputs", "analytical_inputs", "final_publication"}
    assert payload(progress)["status"] == "complete"
    assert "purpose_inputs" not in payload(progress)
    assert "analytical_inputs" not in payload(progress)

    # An interrupted annual run may still have old experimental output.
    # Recovery must neither validate nor regenerate those retired files.
    legacy.mkdir()
    obsolete = legacy / "Education.csv.complete.json"
    obsolete.write_text("invalid obsolete marker")
    for stage in ("global", "mission"):
        formation(root, "--resume-from", stage)
        assert all(p.read_bytes() == content for p, content in evidence.items())
        assert payload(manifest)["final_publication"] == publication
        assert manifest.read_bytes() == durable
        assert "trajectory" not in payload(progress)["stages"]
        assert list(legacy.iterdir()) == [obsolete]
        assert obsolete.read_text() == "invalid obsolete marker"

    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    turn = root / "turn.csv"
    turn.write_text(HEADER + "Education,8000,50,,\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn)
    turn.write_text(HEADER + "Retirement,,,100,100\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn,
        "--additional-capital", "2000", "--additional-monthly-sip", "100")
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    cli(root, "lts.runner", "--as-of", AS_OF)
    assert payload(data / "lfs/reviewed_capital.json")["status"] == "COMMITTED"
    assert (data / "lts/execution_playbook.csv").is_file()
    assert payload(data / "lts/manifest.json")["target_capital"] == "22000.00"
    assert list(legacy.iterdir()) == [obsolete]
