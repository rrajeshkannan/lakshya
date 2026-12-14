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
    (lps / "funds_in_scope.csv").write_text("isin,asset_class,is_elss\nX,equity,no\nY,equity,no\n")
    (lfs / "purpose.csv").write_text(
        "name,due,desired,monthly_plan\nEducation,2036-09-06,30000,100\nRetirement,2036-09-06,35000,100\n")
    (lps / "purchase_constraints.csv").write_text(
        "isin,kind,minimum,increment,increment_basis,verified_on,valid_until,source\n"
        + "".join(f"{isin},{kind},1,0.01,ZERO,2026-09-01,,synthetic\n"
                  for isin in ("X", "Y") for kind in ("INITIAL", "ADDITIONAL", "MONTHLY_SIP")))
    write_rows(lps / "settlement_mapping.csv", MAPPING, [])
    # Strictly increasing histories with different growth, same protection.
    # X is analytically dominant; post-T NAVs are available but excluded from LFS.
    history = list(pd.date_range("2013-01-01", "2026-09-01", freq="MS"))
    for index, (isin, growth) in enumerate((("X", 1.15), ("Y", 1.03)), start=1):
        dates = history + [pd.Timestamp(T + timedelta(days=i)) for i in range(31)]
        navs = [100 / growth ** ((pd.Timestamp(T) - dt).days / 365.25) for dt in history] + [100.0] * 31
        NavEvidenceStore(data / "nav" / f"{isin}.json").create(
            isin=isin, scheme_code=index, source="synthetic", retrieved_at="2026-10-07T00:00:00+05:30",
            nav=pd.DataFrame({"date": dates, "nav": navs}))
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
    assert D(plan["portfolio_market_value"]) == 20000
    assert D(plan["additional_capital"]) == 2000
    assert D(plan["target_capital"]) == 22000
    assert D(plan["monthly_sip_total"]) == 300
    assert plan["purchase_preflight"]["status"] == "CHECKED_AT_PLAN_DATE"
    for filename, column, expected in (("additional_investment_plan.csv", "investment_amount", D(1000)),
                                       ("monthly_sip_plan.csv", "monthly_sip_amount", D(150))):
        values = rows(lts / filename)
        assert {investor: sum((D(r[column]) for r in values if r["investor"] == investor), D(0))
                for investor in ("Amma", "Appanna")} == {"Amma": expected, "Appanna": expected}
    assert (ledger.read_bytes(), positions.read_bytes()) == original
    manifest = lps / "transition_manifest.json"
    orders = payload(manifest)["orders"]
    assert orders and sum((D(o["units_to_redeem"]) for o in orders), D(0)) == 100
    assert all(o["source_isin"] == "Y" and o["target_isin"] == "X" and o["purpose"] == "Retirement" for o in orders)
    assert [r["order_id"] for r in rows(lts / "execution_playbook.csv")] == [o["order_id"] for o in orders]
    # Explicitly accept virtual re-slicing before physical trades.
    cli(root, "lps.runner", "--as-of", AS_OF, "--accept-retained", sha256_file(lts / "manifest.json"))
    ps, ts = book(root)
    assert ledger.read_bytes() == original[0]
    assert {p.purpose: p.units for p in ps if p.id.folio == "X1" and p.units} == {"Education": D(80), "Retirement": D(20)}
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
        output = cli(root, "lps.runner", "--as-of", day)
        assert "difference" in output
        observed = payload(manifest)["orders"]
        assert all(o["status"] == ("PARTIAL" if wave == 0 else "SETTLED") for o in observed)
        assert all(D(o["execution_progress"]["recorded_amount_difference"]) == wave+1 for o in observed)
        assert all(len(o["redemption_evidence"]) == wave+1 and len(o["purchase_evidence"]) == wave+1 for o in observed)
        ps, _ = book(root)
        assert all(p.purpose for p in ps if p.units)
    before = (ledger.read_bytes(), positions.read_bytes(), manifest.read_bytes())
    cli(root, "lps.runner", "--as-of", day)
    assert (ledger.read_bytes(), positions.read_bytes(), manifest.read_bytes()) == before
    assert exact_purpose_capital_from_positions(positions) == {
        "Education": D(8000), "Retirement": D(12000)-2*len(orders)}
    # Execute the separately planned bonus as a factual purchase, not as
    # a redemption settlement. Reuse the actual folio when applicable.
    next_day = date.fromisoformat(day) + timedelta(days=1)
    bonus = [r for r in rows(lts / "additional_investment_plan.csv") if D(r["investment_amount"])]
    intended = {}
    for r in bonus:
        folio = actual(r["investor"], r["folio"], r["isin"])
        paid = D(r["investment_amount"])
        history[r["investor"]].append(tx(next_day, "Purchase", r["investor"], folio, r["isin"],
                                        paid/100, paid, 100, "separate bonus"))
        intended[(r["investor"], folio, r["isin"])] = r["purpose"]
    for investor in ("Amma", "Appanna"):
        observe(root, investor, history[investor])
    review = root / "bonus_review.csv"
    cli(root, "lps.runner", "--as-of", next_day, "--review-output", review)
    if review.exists():
        accepted = []
        for holding, allocation in read_allocations(review).items():
            for row in allocation:
                row["purpose"] = intended[holding]
                accepted.append(row)
        decision = root / "bonus_accepted.csv"
        write_review(decision, accepted)
        cli(root, "lps.runner", "--as-of", next_day, "--attribution", decision)
    book(root)
    assert exact_purpose_capital_from_positions(positions) == {
        "Education": D(8000), "Retirement": D(14000)-2*len(orders)}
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
    formation(root, "--resume-from", "mission", "--purposes", "Education")
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF, error="publication missing")
    assert not (root / "output" / "purpose_staging" / AS_OF).exists()
