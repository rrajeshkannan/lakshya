"""System acceptance: comparative formation and selective recovery.

Run the real LFS CLI in independent synthetic workspaces. The only injected
failure is at the parent process's durable Composition publication boundary.
No scientific function is mocked or replaced.
"""
from __future__ import annotations

from datetime import timedelta
from math import sqrt
import shutil

import pandas as pd
import pytest

from core.hashing import sha256_file
from lps.nav_evidence import NavEvidenceStore
from test_annual_lifecycle import AS_OF, T, book, cli, payload, rows, seed


def comparative_seed(root):
    seed(root)
    # X: steadier long-run growth, frequent moderate adversity.
    # Y: faster growth, mostly quiet, but rare deep adversity.
    # Different Protection dimensions prefer different Funds; no built-in
    # assumption about which Composition the FINAL compromise selects.
    dates = list(pd.date_range("2013-01-01", "2026-09-01", freq="MS"))
    for index, (isin, growth) in enumerate((("X", 1.10), ("Y", 1.18)), start=1):
        values = []
        for i, dt in enumerate(dates):
            trend = 100 / growth ** ((pd.Timestamp(T) - dt).days / 365.25)
            adversity = (0.85 if i % 3 != 0 else 1.0) if isin == "X" else (
                0.60 if i % 24 == 12 else 1.0)
            values.append(trend * adversity)
        # A deliberately extreme post-boundary observation must not enter
        # any formation fingerprint. Current observed holdings stay at 100.
        future = dates + [pd.Timestamp(T), pd.Timestamp(T + timedelta(days=1))]
        navs = values + [100.0, 10000.0 if isin == "X" else 1.0]
        nav_path = root / "data" / "nav" / f"{isin}.json"
        nav_path.unlink()
        NavEvidenceStore(nav_path).create(
            isin=isin, scheme_code=index, source="synthetic comparative",
            retrieved_at="2026-09-08T00:00:00+05:30",
            nav=pd.DataFrame({"date": future, "nav": navs}),
        )
    book(root)


def run_formation(root, workers, *, module="lfs.runner", error=None):
    return cli(root, module, "--as-of", AS_OF, "--workers", workers,
               "--bootstrap-resamples", "20", "--bootstrap-seed", "20260906",
               error=error)


def scientific_artifacts(root):
    """Compare scientific bytes, excluding runtime telemetry and index metadata."""
    out = root / "output"
    files = [p for directory in ("stages", "goals", "audits")
             for p in (out / directory).rglob("*.csv")]
    files += [p for p in (out / "fingerprints" / "composition").glob("*.json")
              if not p.name.startswith(".")]
    files.append(root / "data" / "lfs" / "purpose_summaries.csv")
    return {str(p.relative_to(root)): sha256_file(p) for p in files}


def candidates(root):
    return {r["composition"] for r in rows(root / "output" / "stages" / "composition_candidates.csv")}


def assert_comparative(root):
    out = root / "output"
    admitted = candidates(root)
    assert len(admitted) > 2
    multi = {identity for identity in admitted if "," in identity.split("|")[0]}
    assert multi, "The fixture must exercise actual multi-Fund Compositions."
    assert not rows(out / "audits" / f"fund_frontier_audit_{AS_OF}.csv"), (
        "Both deliberately contrasting Funds should survive the FUND gate.")
    global_ids = {r["composition"] for r in rows(out / "stages" / "global_survivors.csv")}
    assert len(global_ids) > 1 and global_ids <= admitted
    for identity in admitted:
        full = payload(out / "fingerprints" / "composition" / f"{identity}.json")
        compact = payload(out / "fingerprints" / "composition" / f"{identity}.evidence.json")
        assert full["composition"] == compact["composition"] == identity
        assert full["elevation"] == compact["elevation"]
        assert full["protection"] == compact["protection"]
        assert max(r["date"][:10] for r in full["nav"]) == AS_OF
        assert full["nav"][-1]["nav"] == pytest.approx(100.0, abs=1e-8)

    summaries = rows(root / "data" / "lfs" / "purpose_summaries.csv")
    assert {r["purpose"] for r in summaries} == {"Education", "Retirement"}
    assert any(r["selection_status"] == "comparative" for r in summaries), (
        "The fixture must exercise actual comparative FINAL, not only singleton winners.")
    for summary in summaries:
        purpose = summary["purpose"]
        survivors = {r["composition"] for r in rows(out / "stages" / f"mission_survivors_{purpose}.csv")}
        assert survivors <= global_ids
        assert summary["primary_winner"] in survivors
        assert int(summary["population_size"]) == len(survivors)
        if summary["selection_status"] != "comparative":
            continue
        prefix = out / "goals" / purpose / f"final_{purpose}"
        signatures = rows(prefix.with_name(prefix.name + "_signatures.csv"))
        scores = rows(prefix.with_name(prefix.name + "_results.csv"))
        by_id = {r["composition"]: r for r in scores}
        assert set(by_id) == survivors
        # Independent arithmetic check of the primary objective using the
        # published relative desirability coordinates, not the production
        # score_compromises implementation.
        for signature in signatures:
            distances = [1.0-float(v) for k, v in signature.items() if k != "composition"]
            assert distances and all(0 <= d <= 1 for d in distances)
            score = by_id[signature["composition"]]
            assert float(score["l2_distance"]) == pytest.approx(sqrt(sum(d*d for d in distances)))
            assert float(score["linf_distance"]) == pytest.approx(max(distances))
        assert float(summary["primary_l2_distance"]) == pytest.approx(
            min(float(r["l2_distance"]) for r in scores))
        assert int(summary["bootstrap_resamples"]) == 20


@pytest.fixture(scope="module")
def comparative(tmp_path_factory):
    source = tmp_path_factory.mktemp("comparative_source")
    comparative_seed(source)
    baseline = source.parent / (source.name + "_baseline")
    shutil.copytree(source, baseline)
    run_formation(baseline, 1)
    assert_comparative(baseline)
    return source, baseline


def test_comparative_parallel_equivalence(comparative, tmp_path):
    source, baseline = comparative
    parallel = tmp_path / "parallel"
    shutil.copytree(source, parallel)
    run_formation(parallel, 2)
    assert_comparative(parallel)
    assert scientific_artifacts(parallel) == scientific_artifacts(baseline)


def test_interrupted_composition_stage_reuses_completed_work(comparative, tmp_path):
    source, baseline = comparative
    root = tmp_path / "interrupted"
    shutil.copytree(source, root)
    # Fail deterministically after two full fingerprints AND their compact
    # evidence have been published, before the stage completion index.
    # Run as a script module with a guarded entry point for spawn workers.
    (root / "interrupt_formation.py").write_text("""
def main():
    from lfs.mission import composition_evidence_stage as evidence_stage
    from lfs.runner import main as run
    original = evidence_stage.persist_fingerprint
    completed = 0
    def interrupt_after_two(*args, **kwargs):
        nonlocal completed
        result = original(*args, **kwargs)
        completed += 1
        if completed == 2:
            raise RuntimeError("SYSTEM_ACCEPTANCE_INTERRUPTED_AFTER_TWO")
        return result
    evidence_stage.persist_fingerprint = interrupt_after_two
    run()

if __name__ == "__main__":
    main()
""")
    run_formation(root, 2, module="interrupt_formation",
                  error="SYSTEM_ACCEPTANCE_INTERRUPTED_AFTER_TWO")
    out = root / "output"
    directory = out / "fingerprints" / "composition"
    completed = {p.name: (sha256_file(p), p.stat().st_mtime_ns, p.stat().st_ino)
                 for p in directory.glob("*.json") if not p.name.startswith(".")}
    assert len(completed) == 4  # Two complete fingerprints plus two sidecars.
    assert not (directory / ".checkpoint_index.json").exists()
    assert not (out / "stages" / "global_survivors.csv").exists()
    assert not (root / "data" / "lfs" / "purpose_summaries.csv").exists()
    # Add a truncated, unpublished work unit to represent an incomplete
    # artifact. It must be treated as missing, not accepted as evidence.
    remaining = sorted(candidates(baseline) - {p.name.removesuffix(".json")
                       for p in directory.glob("*.json") if not p.name.endswith(".evidence.json")})
    assert remaining
    (directory / f"{remaining[0]}.json").write_text('{"schema_version":')
    run_formation(root, 2)
    stage = payload(root / "output" / ".runtime" / "formation_run.json")["stages"]["composition_evidence"]
    assert stage["reused"] == 2
    assert stage["newly_computed"] == len(candidates(baseline)) - 2
    for name, prior in completed.items():
        path = directory / name
        assert (sha256_file(path), path.stat().st_mtime_ns, path.stat().st_ino) == prior
    assert_comparative(root)
    assert scientific_artifacts(root) == scientific_artifacts(baseline)


def test_changed_nav_cannot_reuse_comparative_workspace(comparative, tmp_path):
    _, baseline = comparative
    root = tmp_path / "changed_nav"
    shutil.copytree(baseline, root)
    before = scientific_artifacts(root)
    # A source correction before T is a new scientific input boundary.
    # The source remains syntactically valid and the applicable NAV at T
    # remains unchanged. Existing evidence must not be silently relabelled.
    nav = root / "data" / "nav" / "X.json"
    import json
    data = payload(nav)
    observation = next(r for r in data["observations"] if r["date"][:10] < AS_OF)
    observation["nav"] *= 1.01
    nav.write_text(json.dumps(data))
    run_formation(root, 2, error="Analytical inputs changed")
    assert scientific_artifacts(root) == before
