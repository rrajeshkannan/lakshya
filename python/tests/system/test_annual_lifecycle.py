"""System acceptance: real runner processes and persisted handoffs.

Only the external world is synthetic: NAV source observations, normalized
CAS history and human decisions. Never copy or access repository data/.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import pandas as pd
import pytest

from core.hashing import sha256_file
from lps.attribution_review import FIELDS, read_allocations, write_review
from lps.cas_import.runner import persist_investor_observation
from lps.nav_evidence import NavEvidenceStore
from lps.position_persistence import read_positions
from lps.positions import physical_position_totals, physical_transaction_totals
from lps.purpose_capital import exact_purpose_capital_from_positions
from lps.transaction_persistence import read_transactions
from lps.transactions import Transaction

T = date(2026, 9, 6)
AS_OF = T.isoformat()
ROOT = Path(__file__).resolve().parents[3]
HEADER = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
MAPPING = ("order_id", "actual_folio", "actual_units", "actual_amount", "settled_date", "leg")


def cli(root, module, *args, error=None):
    env = dict(os.environ, PYTHONPATH=str(root / "python"), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", module, *map(str, args)], cwd=root,
                       env=env, capture_output=True, text=True, timeout=180)
    output = p.stdout + "\n" + p.stderr
    if error:
        assert p.returncode != 0 and error in output, output
    else:
        assert p.returncode == 0, output
    return output


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def payload(path):
    return json.loads(path.read_text())


def write_rows(path, fields, records):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)


def observe(root, investor, history, **kwargs):
    lps = root / "data" / "lps"
    return persist_investor_observation(
        investor, history, positions_path=lps / "positions.csv",
        transactions_path=lps / "transactions.csv", **kwargs)


def tx(day, kind, investor, folio, isin, units, amount, nav, description):
    return Transaction(day, kind, investor, folio, isin, D(units), D(amount), D(nav), description)


def book(root):
    lps = root / "data" / "lps"
    ps, ts = read_positions(lps / "positions.csv"), read_transactions(lps / "transactions.csv")
    assert physical_position_totals(ps) == physical_transaction_totals(ts)
    return ps, ts


def seed(root):
    # Copy only source packages, not real data, input or output.
    for package in ("core", "lps", "lfs", "lts"):
        shutil.copytree(ROOT / "python" / package, root / "python" / package,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    data = root / "data"
    for name in ("lps", "lfs", "lts", "nav"):
        (data / name).mkdir(parents=True)
    lps, lfs = data / "lps", data / "lfs"
    (lps / "funds_in_scope.csv").write_text("isin,asset_class,is_elss,formation_eligible\nX,equity,no,yes\nY,equity,no,yes\n")
    (lfs / "purpose.csv").write_text(
        "name,due,desired,monthly_plan\nEducation,2036-09-06,30000,100\nRetirement,2036-09-06,35000,100\n")
    (lps / "purchase_constraints.csv").write_text(
        "isin,minimum_lumpsum,minimum_sip,minimum_additional\n"
        "X,1,1,1\nY,1,1,1\n")
    write_rows(lps / "settlement_mapping.csv", MAPPING, [])
    # Strictly increasing histories with different growth, same protection.
    # X is analytically dominant; post-T NAVs are available but excluded from LFS.
    history = list(pd.date_range("2013-01-01", "2026-09-01", freq="MS"))
    for index, (isin, growth) in enumerate((("X", 1.15), ("Y", 1.03)), start=1):
        dates = history + [pd.Timestamp(T + timedelta(days=i)) for i in range(31)]
        navs = [100 / growth ** ((pd.Timestamp(T) - dt).days / 365.25) for dt in history] + [100.0] * 31
        NavEvidenceStore(data / "nav" / f"{isin}.json").create(
            isin=isin, scheme_code=index, source="synthetic", retrieved_at="2026-10-07T00:00:00+05:30",
            nav=pd.DataFrame({"date": dates, "nav": navs}),
            scheme_metadata={"schemeName": "Synthetic Fund X, Direct Growth"} if isin == "X" else {})
    observe(root, "Amma", [tx(date(2015, 1, 1), "Purchase", "Amma", "X1", "X", 100, 5000, 50, "opening")])
    observe(root, "Appanna", [tx(date(2015, 1, 1), "Purchase", "Appanna", "Y1", "Y", 100, 5000, 50, "opening")])
    initial = root / "initial_attribution.csv"
    cli(root, "lps.runner", "--as-of", AS_OF, "--review-output", initial)
    decisions = rows(initial)
    for row in decisions:
        row["purpose"] = "Education" if row["isin"] == "X" else "Retirement"
    accepted = root / "initial_accepted.csv"
    write_rows(accepted, FIELDS, decisions)
    cli(root, "lps.runner", "--as-of", AS_OF, "--attribution", accepted)
    assert exact_purpose_capital_from_positions(lps / "positions.csv") == {"Education": D(10000), "Retirement": D(10000)}
    book(root)


def formation(root, *options):
    return cli(root, "lfs.runner", "--as-of", AS_OF, "--workers", "1",
               "--bootstrap-resamples", "20", *options)


@pytest.fixture(scope="module")
def formed(tmp_path_factory):
    root = tmp_path_factory.mktemp("synthetic_annual")
    seed(root)
    formation(root)
    data = root / "data"
    summaries = rows(data / "lfs" / "purpose_summaries.csv")
    assert {r["purpose"] for r in summaries} == {"Education", "Retirement"}
    assert all(r["primary_winner"] == "X|X=1.0000" or r["primary_winner"] == "X|X=1.0" for r in summaries)
    assert payload(data / "lfs" / "manifest.json")["final_publication"]["as_of"] == AS_OF
    assert {r["loser"] for r in rows(root / "output" / "audits" / f"fund_frontier_audit_{AS_OF}.csv")} == {"Y"}
    assert {r["dominator"] for r in rows(root / "output" / "audits" / f"fund_frontier_audit_{AS_OF}.csv")} == {"X"}
    for path in (root / "output" / "fingerprints" / "composition").glob("*.json"):
        fp = payload(path)
        if fp.get("kind") == "composition_fingerprint":
            assert max(r["date"][:10] for r in fp["nav"]) <= AS_OF
    return root


@pytest.fixture
def workspace(formed, tmp_path):
    root = tmp_path / "workspace"
    shutil.copytree(formed, root)
    return root


def test_annual_review_transition_and_staggered_execution(workspace):
    root = workspace
    data = root / "data"
    lps, lfs, lts = (data / name for name in ("lps", "lfs", "lts"))
    ledger, positions = lps / "transactions.csv", lps / "positions.csv"
    original = (ledger.read_bytes(), positions.read_bytes())
    summary = (lfs / "purpose_summaries.csv").read_bytes()
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    directory = root / "output" / "purpose_staging" / AS_OF
    turn = root / "turn.csv"
    turn.write_text(HEADER + "Education,8000,50,,\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn)
    state = payload(directory / "staging_state.json")
    assert state["pool_capital"] == 2000 and state["pool_monthly_sip"] == 50
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF, error="common-pool balances remain")
    turn.write_text(HEADER + "Retirement,,,100,100\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn,
        "--additional-capital", "2000", "--additional-monthly-sip", "100")
    assert payload(directory / "staging_state.json")["pool_capital"] == 0
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    reviewed = payload(lfs / "reviewed_capital.json")
    assert {k: D(v) for k, v in reviewed["target_capital"].items()} == {"Education": D(8000), "Retirement": D(14000)}
    assert (lfs / "purpose_summaries.csv").read_bytes() == summary
    cli(root, "lts.runner", "--as-of", AS_OF)
    plan = payload(lts / "manifest.json")
    assert plan["lot_locks_applied"] and plan["capital_source"] == "reviewed"
    # LTS allocates rational Decimal shares under its existing 1e-8
    # planning tolerance. Factual holdings and payable budgets stay exact.
    assert abs(D(plan["portfolio_market_value"]) - D(20000)) <= D("0.00000001")
    slices = rows(lts / "materialized_transition_slices.csv")
    assert sum((D(r["market_value"]) for r in slices), D(0)) == 20000
    assert {isin: sum((D(r["units"]) for r in slices if r["current_isin"] == isin), D(0))
            for isin in ("X", "Y")} == {"X": D(100), "Y": D(100)}
    assert D(plan["additional_capital"]) == 2000
    assert D(plan["target_capital"]) == 22000
    assert D(plan["monthly_sip_total"]) == 300
    assert plan["purchase_preflight"]["status"] == "CHECKED_MINIMUMS"
    for filename, column, expected in (("additional_investment_plan.csv", "investment_amount", D(1000)),
                                       ("monthly_sip_plan.csv", "monthly_sip_amount", D(150))):
        values = rows(lts / filename)
        assert all(r["as_of"] == AS_OF and r["isin"] == "X"
                   and r["scheme_name"] == "Synthetic Fund X, Direct Growth" for r in values)
        assert {investor: sum((D(r[column]) for r in values if r["investor"] == investor), D(0))
                for investor in ("Amma", "Appanna")} == {"Amma": expected, "Appanna": expected}
    assert (ledger.read_bytes(), positions.read_bytes()) == original
    manifest = lps / "transition_manifest.json"
    orders = payload(manifest)["orders"]
    assert orders and sum((D(o["units_to_redeem"]) for o in orders), D(0)) == 100
    assert all(o["source_isin"] == "Y" and o["target_isin"] == "X" for o in orders)
    assert {o["purpose"] for o in orders} == {"Education", "Retirement"}
    # Larger Retirement target absorbs the 10k retained X holding first.
    # Remaining gaps: Education 8000, Retirement 4000. Redemption funds
    # 5/6 of each gap; the separate bonus funds 1/6.
    for purpose, gap in (("Education", D(8000)), ("Retirement", D(4000))):
        planned = sum((D(o["units_to_redeem"])*100 for o in orders if o["purpose"] == purpose), D(0))
        assert abs(planned - gap*D(5)/6) <= D("0.10")*len(orders)
    playbook = rows(lts / "execution_playbook.csv")
    assert [r["order_id"] for r in playbook] == [o["order_id"] for o in orders]
    assert all(r["as_of"] == AS_OF and r["source_scheme_name"] == ""
               and r["target_scheme_name"] == "Synthetic Fund X, Direct Growth" for r in playbook)
    assert all(not ({"source_scheme_name", "target_scheme_name", "as_of"} & set(o)) for o in orders)
    # A new or resumed Formation must stop before touching existing analysis.
    analysis_paths = [lfs / "purpose_summaries.csv", lfs / "manifest.json",
                      root / "output" / ".runtime" / "formation_run.json", manifest]
    before_guard = {p: p.read_bytes() for p in analysis_paths}
    for options in ((), ("--resume-from", "mission")):
        stopped = cli(root, "lfs.runner", "--as-of", AS_OF, "--workers", "1",
                      *options, error="Formation blocked")
        assert "PENDING" in stopped and "Step 2" in stopped
        assert {p: p.read_bytes() for p in analysis_paths} == before_guard
    # Explicitly accept virtual re-slicing before physical trades.
    cli(root, "lps.runner", "--as-of", AS_OF, "--accept-retained", sha256_file(lts / "manifest.json"))
    ps, ts = book(root)
    assert ledger.read_bytes() == original[0]
    assert {p.purpose: p.units for p in ps if p.id.folio == "X1" and p.units} == {"Retirement": D(100)}
    expected_units = defaultdict(D)
    expected_units[("Amma", "X1", "X", "Retirement")] = D(100)
    purpose_slices = {("Amma", "X1", "X", "Retirement"):
                      next(p.id.slice for p in ps if p.id.folio == "X1" and p.units)}
    differences = defaultdict(D)

    def accept_exceptions(review, day):
        if not review.exists():
            return
        accepted = []
        for holding, allocation in read_allocations(review).items():
            digest = allocation[0]["observation_sha256"]
            for key, units in sorted(expected_units.items()):
                if key[:3] == holding and units:
                    accepted.append(dict(zip(FIELDS, (*holding, purpose_slices[key],
                                                        units, key[3], digest))))
        decision = review.with_name(review.stem + "_accepted.csv")
        write_review(decision, accepted)
        cli(root, "lps.runner", "--as-of", day, "--attribution", decision)

    def check_attribution():
        active, _ = book(root)
        actual_units = defaultdict(D)
        for p in active:
            if p.units:
                actual_units[(p.id.investor, p.id.folio, p.id.isin, p.purpose)] += p.units
        assert dict(actual_units) == dict(expected_units)
        capitals = defaultdict(D)
        for key, units in expected_units.items():
            capitals[key[3]] += units * 100
        assert exact_purpose_capital_from_positions(positions) == dict(capitals)
        return capitals
    history = defaultdict(list)
    for transaction in ts:
        history[transaction.investor].append(transaction)
    mapping = []
    folios = {}
    def actual(investor, folio, isin):
        if not folio.startswith("NEW_FOLIO_"):
            return folio
        key = (investor, folio, isin)
        if key not in folios:
            folios[key] = f"ACTUAL-{len(folios)+1}"
        return folios[key]

    # Simulated execution with two separate redemption/purchase tranches
    # per order, interleaved, and a genuine difference of 1 per purchase.
    for wave in range(2):
        for index, o in enumerate(orders):
            sell_day = T + timedelta(days=1 + 2 * (wave * len(orders) + index))
            buy_day = sell_day + timedelta(days=1)
            units = D(o["units_to_redeem"]) / 2
            proceeds = units * 100
            paid = proceeds - 1
            oid = o["order_id"]
            folio = actual(o["target_investor"], o["target_folio"], o["target_isin"])
            history[o["source_investor"]].append(tx(sell_day, "Redemption", o["source_investor"], o["source_folio"], "Y",
                                                    -units, -proceeds, 100, f"{oid} tranche {wave}"))
            history[o["target_investor"]].append(tx(buy_day, "Purchase", o["target_investor"], folio, "X",
                                                    paid/100, paid, 100, f"{oid} tranche {wave}"))
            key = (o["target_investor"], folio, "X", o["purpose"])
            expected_units[key] += paid/100
            purpose_slices[key] = o["target_slice"]
            differences[o["purpose"]] += 1
            mapping.extend([
                dict(zip(MAPPING, (oid, o["source_folio"], units, proceeds, sell_day.isoformat(), "REDEEM"))),
                dict(zip(MAPPING, (oid, folio, paid/100, paid, buy_day.isoformat(), "PURCHASE"))),
            ])
        for investor in ("Amma", "Appanna"):
            observe(root, investor, history[investor])
        if wave:
            mapping.extend(dict(zip(MAPPING, (o["order_id"], "", "", "", "", "CLOSE"))) for o in orders)
        write_rows(lps / "settlement_mapping.csv", MAPPING, mapping)
        day = (T + timedelta(days=2 * ((wave+1)*len(orders)))).isoformat()
        review = root / f"wave_{wave}_review.csv"
        output = cli(root, "lps.runner", "--as-of", day, "--review-output", review)
        assert "difference" in output
        observed = payload(manifest)["orders"]
        assert all(o["status"] == ("PARTIAL" if wave == 0 else "SETTLED") for o in observed)
        assert all(D(o["execution_progress"]["recorded_amount_difference"]) == wave+1 for o in observed)
        assert all(len(o["redemption_evidence"]) == wave+1 and len(o["purchase_evidence"]) == wave+1 for o in observed)
        book(root)
        # A reused previously dedicated target may now carry another
        # Purpose after retained acceptance. Do not assume its purchases
        # were automatically attributed; explicitly resolve the exception
        # after both tranches are observed.
        if wave:
            accept_exceptions(review, day)
            check_attribution()
    before = (ledger.read_bytes(), positions.read_bytes(), manifest.read_bytes())
    cli(root, "lps.runner", "--as-of", day)
    assert (ledger.read_bytes(), positions.read_bytes(), manifest.read_bytes()) == before
    capitals = check_attribution()
    assert sum(capitals.values(), D(0)) == D(20000)-2*len(orders)
    # Execute the separately planned bonus as a factual purchase, not as
    # a redemption settlement. Reuse the actual folio when applicable.
    next_day = date.fromisoformat(day) + timedelta(days=1)
    bonus = [r for r in rows(lts / "additional_investment_plan.csv") if D(r["investment_amount"])]
    for r in bonus:
        folio = actual(r["investor"], r["folio"], r["isin"])
        paid = D(r["investment_amount"])
        history[r["investor"]].append(tx(next_day, "Purchase", r["investor"], folio, r["isin"],
                                        paid/100, paid, 100, "separate bonus"))
        key = (r["investor"], folio, r["isin"], r["purpose"])
        expected_units[key] += paid/100
        purpose_slices[key] = r["slice"]
    for investor in ("Amma", "Appanna"):
        observe(root, investor, history[investor])
    review = root / "bonus_review.csv"
    cli(root, "lps.runner", "--as-of", next_day, "--review-output", review)
    accept_exceptions(review, next_day)
    capitals = check_attribution()
    assert sum(capitals.values(), D(0)) == D(22000)-2*len(orders)
    for purpose, target in (("Education", D(8000)), ("Retirement", D(14000))):
        # Three-decimal execution units and paise funding legitimately
        # round an individual Purpose's planning amount; the total factual
        # units and all paid amounts are independently checked exactly.
        bound = D("0.10")*len(orders) + D("0.01")*len(bonus)
        assert abs(capitals[purpose] + differences[purpose] - target) <= bound
    assert all(o["status"] == "SETTLED" for o in payload(manifest)["orders"])


def test_real_runner_checkpoint_recovery_is_equivalent(workspace):
    root = workspace
    out = root / "output"
    fingerprints = {p: sha256_file(p) for p in (out / "fingerprints" / "composition").glob("*.json")}
    final = out / "goals" / "Education" / "final_Education_summary.csv"
    mission = out / "stages" / "mission_survivors_Education.csv"
    baseline = {p: p.read_bytes() for p in (final, mission, out / "stages" / "global_survivors.csv",
                root / "data" / "lfs" / "purpose_summaries.csv")}
    final.unlink()
    formation(root, "--resume-from", "mission")
    assert all(p.read_bytes() == expected for p, expected in baseline.items())
    mission.unlink()
    cli(root, "lfs.runner", "--as-of", AS_OF, "--workers", "1", "--bootstrap-resamples", "20",
        "--resume-from", "mission", error="MISSION checkpoints are stale or absent")
    formation(root, "--resume-from", "global")
    assert all(p.read_bytes() == expected for p, expected in baseline.items())
    assert all(sha256_file(p) == h for p, h in fingerprints.items())


def test_stale_and_partial_formation_cannot_authorize_family_review(workspace):
    root = workspace
    intent = root / "data" / "lfs" / "purpose.csv"
    original = intent.read_bytes()
    intent.write_bytes(original.replace(b"30000", b"31000"))
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF, error="changed since MISSION")
    assert not (root / "output" / "purpose_staging" / AS_OF).exists()
    intent.write_bytes(original)
    partial_output = formation(root, "--resume-from", "mission", "--purposes", "Education")
    assert "Partial analysis only" in partial_output
    assert "no whole-family FINAL publication" in partial_output
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF, error="publication missing")
    assert not (root / "output" / "purpose_staging" / AS_OF).exists()


def test_lts_reuses_one_executable_proposal(workspace, monkeypatch, capsys):
    """One normal runner builds slices/playbook/orders once, then reuses them."""
    from functools import partial
    from lts import allocation_cascade, execution_playbook, purchase_constraints, runner

    root = workspace
    data = root / "data"
    lps, lfs, lts = (data / name for name in ("lps", "lfs", "lts"))
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    turn = root / "turn.csv"
    turn.write_text(HEADER + "Education,8000,50,,\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn)
    turn.write_text(HEADER + "Retirement,,,100,100\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn,
        "--additional-capital", "2000", "--additional-monthly-sip", "100")
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)

    calls = defaultdict(int)

    def count(name, function):
        def counted(*args, **kwargs):
            calls[name] += 1
            return function(*args, **kwargs)
        return counted

    monkeypatch.setattr(allocation_cascade, "materialize_transition_slices",
                        count("slices", allocation_cascade.materialize_transition_slices))
    playbook = count("playbook", execution_playbook.build_execution_playbook)
    monkeypatch.setattr(runner, "build_execution_playbook", playbook)
    monkeypatch.setattr(purchase_constraints, "build_execution_playbook", playbook)
    monkeypatch.setattr(execution_playbook, "build_execution_playbook", playbook)
    monkeypatch.setattr(runner, "_orders_from_playbook_rows",
                        count("orders", runner._orders_from_playbook_rows))

    # Run the actual CLI body in-process against the synthetic annual book.
    positions = lps / "positions.csv"
    transactions = lps / "transactions.csv"
    scope = lps / "funds_in_scope.csv"
    summaries = lfs / "purpose_summaries.csv"
    transition = lps / "transition_manifest.json"
    monkeypatch.setattr(runner, "PROJECT_ROOT", root)
    monkeypatch.setattr(runner, "DEFAULT_POSITIONS_PATH", positions)
    monkeypatch.setattr(runner, "DEFAULT_PURPOSE_SUMMARIES_PATH", summaries)
    monkeypatch.setattr(runner, "DEFAULT_TRANSITION_MANIFEST_PATH", transition)
    monkeypatch.setattr(runner, "DEFAULT_PURCHASE_CONSTRAINTS_PATH", lps / "purchase_constraints.csv")
    monkeypatch.setattr(runner, "run_lts_transition", partial(
        runner.run_lts_transition, purposes_path=lfs / "purpose.csv",
        positions_path=positions, transactions_path=transactions,
        purpose_summaries_path=summaries, fund_scope_path=scope,
    ))
    monkeypatch.setattr(runner, "persist_lts_artifacts", partial(
        runner.persist_lts_artifacts, lts_root=lts,
        transactions_path=transactions, fund_scope_path=scope,
    ))
    monkeypatch.setattr(sys, "argv", ["lts.runner", "--as-of", AS_OF])
    runner.main()
    assert dict(calls) == {"slices": 1, "playbook": 1, "orders": 1}
    orders = payload(transition)["orders"]
    assert len(orders) >= 2
    assert "Redemption orders: " + str(len(orders)) in capsys.readouterr().out
    assert payload(lts / "manifest.json")["purchase_preflight"]["status"] == "CHECKED_MINIMUMS"

    # Independent file-based recovery adapters still reproduce the publication.
    regenerated = root / "regenerated_playbook.csv"
    from lts.execution_artifacts import ExecutionArtifactContext
    execution_playbook.write_execution_playbook(
        lts / "materialized_transition_slices.csv", regenerated,
        context=ExecutionArtifactContext(AS_OF, data / "nav"),
    )
    assert regenerated.read_bytes() == (lts / "execution_playbook.csv").read_bytes()
    regenerated_manifest = root / "regenerated_manifest.json"
    runner.write_transition_manifest(lts_manifest_path=lts / "manifest.json",
                                     playbook_path=regenerated, destination=regenerated_manifest)
    assert regenerated_manifest.read_bytes() == transition.read_bytes()
    from lts.tax_preflight import write_tax_preflight_report
    regenerated_tax = root / "regenerated_tax.txt"
    write_tax_preflight_report(slices_path=lts / "materialized_transition_slices.csv",
                               transactions_path=transactions, fund_scope_path=scope,
                               as_of=T, destination=regenerated_tax)
    assert regenerated_tax.read_bytes() == (lts / "tax_preflight_report.txt").read_bytes()

    # A conflicting outstanding proposal must stop before any artifact changes.
    document = payload(transition)
    document["orders"][0]["units_to_redeem"] = "0.001"
    transition.write_text(json.dumps(document))
    before = {p: p.read_bytes() for p in [*lts.iterdir(), transition]}
    with pytest.raises(ValueError, match="reviewed and archived"):
        runner.main()
    assert {p: p.read_bytes() for p in before} == before
