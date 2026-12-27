"""Opt-in synthetic LFS benchmark; never reads repository family data.

Run with python python/tests/system/benchmark_lfs.py --report /tmp/lfs-benchmark.json
Requires psutil in addition to the ordinary test dependencies. Timing is
observational, not a pass/fail SLA. Use a fresh temporary workspace per cold run.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time

import pandas as pd
import psutil

from lps.nav_evidence import NavEvidenceStore
from test_annual_lifecycle import AS_OF, payload, rows
from test_comparative_recovery import comparative_seed, scientific_artifacts


def dense_seed(root):
    comparative_seed(root)
    observations = {}
    for index, isin in enumerate(("X", "Y"), 1):
        path = root / "data" / "nav" / f"{isin}.json"
        frame = pd.DataFrame(payload(path)["observations"])
        frame["date"] = pd.to_datetime(frame["date"])
        historical = frame[frame["date"] <= pd.Timestamp(AS_OF)].set_index("date")["nav"].sort_index()
        # Preserve every original monthly observation and the review print,
        # interpolating synthetic weekday observations between these points.
        dates = historical.index.union(pd.date_range(historical.index.min(), AS_OF, freq="B"))
        dense = historical.reindex(dates).interpolate(method="time")
        path.unlink()
        NavEvidenceStore(path).create(
            isin=isin, scheme_code=index, source="synthetic dense benchmark",
            retrieved_at="2026-09-07T00:00:00+05:30",
            nav=dense.rename("nav").rename_axis("date").reset_index())
        observations[isin] = len(dense)
    return observations


def process_tree_rss(pid):
    try:
        parent = psutil.Process(pid)
        processes = [parent, *parent.children(recursive=True)]
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0
    total = 0
    for process in processes:
        try:
            total += process.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return total


def measure(root, label, workers, resamples, *, resume=None):
    command = [sys.executable, "-m", "lfs.runner", "--as-of", AS_OF,
               "--workers", str(workers), "--bootstrap-resamples", str(resamples),
               "--bootstrap-seed", "20260906"]
    if resume:
        command += ["--resume-from", resume]
    env = dict(os.environ, PYTHONPATH=str(root / "python"), PYTHONDONTWRITEBYTECODE="1",
               OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    peak = 0
    started = time.perf_counter()
    with (root / f"{label}.log").open("w+") as log:
        with subprocess.Popen(command, cwd=root, env=env, stdout=log,
                              stderr=subprocess.STDOUT) as process:
            try:
                while process.poll() is None:
                    peak = max(peak, process_tree_rss(process.pid))
                    if time.perf_counter() - started > 600:
                        raise TimeoutError(f"{label} exceeded 600 seconds")
                    time.sleep(0.1)
            finally:
                if process.poll() is None:
                    try:
                        children = psutil.Process(process.pid).children(recursive=True)
                    except psutil.NoSuchProcess:
                        children = []
                    for child in children:
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    process.kill()
                    process.wait()
            elapsed = time.perf_counter() - started
            if process.returncode:
                log.seek(0)
                raise RuntimeError(f"{label} failed:\n{log.read()}")
    out = root / "output"
    manifest = payload(root / "output" / ".runtime" / "formation_run.json")
    stage_metrics = {
        name: {key: entry[key] for key in ("elapsed_seconds", "total", "newly_computed",
                     "reused", "survivors", "candidates", "purposes") if key in entry}
        for name, entry in manifest["stages"].items()
    }
    summary = rows(root / "data" / "lfs" / "purpose_summaries.csv")
    return {
        "label": label, "workers": workers, "resume_from": resume,
        "wall_seconds": round(elapsed, 3),
        "peak_sampled_tree_rss_mib": round(peak / 2**20, 2),
        "output_file_bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file()),
        "fingerprint_file_bytes": sum(p.stat().st_size for p in (out / "fingerprints" / "composition").glob("*.json")),
        "composition_candidates": len(rows(out / "stages" / "composition_candidates.csv")),
        "global_survivors": len(rows(out / "stages" / "global_survivors.csv")),
        "final_population": {r["purpose"]: int(r["population_size"]) for r in summary},
        "final_selection_status": {r["purpose"]: r["selection_status"] for r in summary},
        "stage_metrics": stage_metrics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--bootstrap-resamples", type=int, default=5000)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="lakshya-synthetic-benchmark-") as work:
        root = Path(work)
        source = root / "source"
        counts = dense_seed(source)
        serial, parallel = root / "cold_one", root / "cold_two"
        shutil.copytree(source, serial)
        shutil.copytree(source, parallel)
        results = [measure(serial, "cold_one", 1, args.bootstrap_resamples)]
        expected = scientific_artifacts(serial)
        results.append(measure(parallel, "cold_two", 2, args.bootstrap_resamples))
        assert scientific_artifacts(parallel) == expected, "Cold worker-count outputs differ"
        assert results[0]["composition_candidates"] > 2, "Benchmark must exercise multi-Fund work"
        results.append(measure(parallel, "warm_full", 2, args.bootstrap_resamples))
        assert scientific_artifacts(parallel) == expected, "Warm full-run outputs differ"
        assert results[-1]["stage_metrics"]["composition_evidence"]["newly_computed"] == 0
        results.append(measure(parallel, "resume_mission", 2, args.bootstrap_resamples, resume="mission"))
        assert scientific_artifacts(parallel) == expected, "MISSION-resume outputs differ"
        report = {
            "workload": {"synthetic": True, "as_of": AS_OF, "nav_observations_by_isin": counts,
                         "bootstrap_resamples": args.bootstrap_resamples},
            "environment": {"platform": platform.platform(), "python": sys.version.split()[0],
                            "pandas": pd.__version__, "cpu_count": os.cpu_count(),
                            "available_cpu_count": os.process_cpu_count(),
                            "host_memory_mib": round(psutil.virtual_memory().total / 2**20)},
            "measurement": "Single trial per mode; sampled process-tree RSS sums include shared pages and can miss short peaks. No production data, no runtime SLA.",
            "scientific_byte_equivalence": True,
            "runs": results,
        }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
