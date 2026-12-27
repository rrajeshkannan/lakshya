"""Two annual boundaries, actual consumption, and human Purpose closure.

Use the actual persisted runner contracts and normalized external CAS
observations. Human archival is deliberate; never delete factual history.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from collections import defaultdict
import shutil

import pandas as pd
import pytest

from core.hashing import sha256_file
from lps.nav_evidence import NavEvidenceStore
from lps.purpose_capital import exact_purpose_capital_from_positions
from test_annual_lifecycle import (
    AS_OF, T, HEADER, MAPPING, book, cli, formation, observe, payload, rows, seed, tx, write_rows,
)

T2 = date(2027, 9, 6)
YEAR2 = T2.isoformat()
INTENT = ("name", "due", "desired", "monthly_plan")


def form_second(root, *options, error=None):
    return cli(root, "lfs.runner", "--as-of", YEAR2, "--workers", 1,
               "--bootstrap-resamples", 20, *options, error=error)


def archive_file(path, directory):
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, directory / path.name)


@pytest.mark.parametrize("discard_output", [False, True],
                         ids=["preserve_previous_workspace", "discard_previous_workspace"])
def test_two_annual_cycles_and_explicit_purpose_closure(tmp_path, discard_output):
    root = tmp_path / "two_years"
    seed(root)
    data = root / "data"
    lps, lfs, lts = (data / name for name in ("lps", "lfs", "lts"))
    intent, summary = lfs / "purpose.csv", lfs / "purpose_summaries.csv"
    approved_review = lfs / "approved_purpose_review.csv"
    positions, ledger = lps / "positions.csv", lps / "transactions.csv"
    transition, mapping = lps / "transition_manifest.json", lps / "settlement_mapping.csv"
    archive = root / "private_archive" / AS_OF
    formation(root)
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    first_review = approved_review.read_bytes()
    assert {r["as_of"] for r in rows(approved_review)} == {AS_OF}
    assert all(r["capital_change_inr"] == "0.00" for r in rows(approved_review))
    cli(root, "lts.runner", "--as-of", AS_OF)
    orders = payload(transition)["orders"]
    assert len(orders) == 2
    assert all(o["source_isin"] == "Y" and o["target_isin"] == "X" and o["purpose"] == "Retirement" for o in orders)
    assert sum((D(o["units_to_redeem"]) for o in orders), D(0)) == 100
    cli(root, "lps.runner", "--as-of", AS_OF, "--accept-retained", sha256_file(lts / "manifest.json"))
    ps, ts = book(root)
    history = defaultdict(list)
    for event in ts:
        history[event.investor].append(event)
    links = []
    for i, order in enumerate(orders, 1):
        # Distinct observed dates make the human evidence links unambiguous.
        sell, buy = T + timedelta(days=2*i-1), T + timedelta(days=2*i)
        oid = order["order_id"]
        units = D(order["units_to_redeem"])
        paid = units * 100
        target = f"Y1-ACTUAL-{i}"
        history[order["source_investor"]].append(tx(
            sell, "Redemption", order["source_investor"], order["source_folio"],
            "Y", -units, -paid, 100, f"{oid} complete sale"))
        history[order["target_investor"]].append(tx(
            buy, "Purchase", order["target_investor"], target,
            "X", units, paid, 100, f"{oid} complete purchase"))
        links.extend([
            dict(zip(MAPPING, (oid, order["source_folio"], units, paid, sell.isoformat(), "REDEEM"))),
            dict(zip(MAPPING, (oid, target, units, paid, buy.isoformat(), "PURCHASE"))),
            dict(zip(MAPPING, (oid, "", "", "", "", "CLOSE"))),
        ])
    for investor in ("Amma", "Appanna"):
        observe(root, investor, history[investor])
    write_rows(mapping, MAPPING, links)
    cli(root, "lps.runner", "--as-of", buy)
    book(root)
    assert exact_purpose_capital_from_positions(positions) == {
        "Education": D(10000), "Retirement": D(10000)}
    assert all(o["status"] == "SETTLED" for o in payload(transition)["orders"])
    old_orders = transition.read_bytes()
    old_plan = {p.name: p.read_bytes() for p in lts.iterdir() if p.is_file()}
    for item in (summary, intent, approved_review, lfs / "manifest.json", lfs / "reviewed_capital.json", positions, ledger, transition, mapping):
        archive_file(item, archive)
    shutil.copytree(lts, archive / "lts")
    original_review = root / "output" / "purpose_staging" / AS_OF
    original_review_hash = sha256_file(original_review / "staging_state.json")
    durable = {p.relative_to(data): sha256_file(p) for p in data.rglob("*") if p.is_file()}
    if discard_output:
        # Normal operating convention: discard the ENTIRE completed
        # workspace, including hidden runtime markers, before the next
        # annual CAS observation. No copying it elsewhere, no selective
        # preservation of checkpoints, and no restore from the archive.
        shutil.rmtree(root / "output")
        assert not (root / "output").exists()
        assert not (archive / "output").exists()
        assert {p.relative_to(data): sha256_file(p) for p in data.rglob("*") if p.is_file()} == durable
        assert {k: D(v) for k, v in payload(lfs / "reviewed_capital.json")["target_capital"].items()} == {
            "Education": D(10000), "Retirement": D(10000)}
        assert {r["as_of"] for r in rows(summary)} == {AS_OF}
        assert (lts / "tax_preflight_report.txt").read_bytes() == old_plan["tax_preflight_report.txt"]
        assert transition.read_bytes() == old_orders
    # The next observation starts from the persisted Transaction history,
    # not from the earlier test's in-memory working copy.
    history = defaultdict(list)
    for event in book(root)[1]:
        history[event.investor].append(event)
    # A year passes: extend historical observations, rather than replacing
    # old source rows. Current applicable X NAV rises from 100 to 120.
    for isin, final in (("X", 120), ("Y", 103)):
        store = NavEvidenceStore(data / "nav" / f"{isin}.json")
        prior = payload(store.path)["observations"]
        dates = pd.date_range(store.latest_date() + pd.Timedelta(days=1), pd.Timestamp(T2), freq="D")
        store.update(isin=isin, retrieved_at="2027-09-07T00:00:00+05:30",
                     nav=pd.DataFrame({"date": dates,
                        "nav": [100 + (final - 100) * i / len(dates) for i in range(1, len(dates)+1)]}))
        assert payload(store.path)["observations"][-len(prior):] == prior
    # Actual Education consumption, not a synthetic withdrawal of virtual
    # capital. Its dedicated holding sells 60 units at the observed NAV.
    history["Amma"].append(tx(T2, "Redemption", "Amma", "X1", "X", -60, -7200, 120,
                              "human-confirmed Education consumption"))
    observe(root, "Amma", history["Amma"])
    cli(root, "lps.runner", "--as-of", YEAR2)
    book(root)
    assert exact_purpose_capital_from_positions(positions) == {
        "Education": D(4800), "Retirement": D(12000)}
    assert transition.read_bytes() == old_orders
    if discard_output:
        # Only the new annual outcome journal may be recreated by LPS.
        # No analytical or prior-year review workspace can survive.
        assert {p.name for p in (root / "output").iterdir()} == {"annual_run.log"}
        journal = (root / "output" / "annual_run.log").read_text()
        assert f"LPS observation completed at {YEAR2}." in journal
        assert journal.count("Accomplished:") == 1
        assert "Purpose Staging committed" not in journal
        assert not (archive / "output").exists()
        # LPS observation/reconciliation has not invalidated or changed the
        # previous year's published decision or the reserved tax estimate.
        for name in ("purpose_summaries.csv", "reviewed_capital.json"):
            assert (lfs / name).read_bytes() == (archive / name).read_bytes()
        assert (lts / "tax_preflight_report.txt").read_bytes() == old_plan["tax_preflight_report.txt"]
        assert all(sha256_file(data / p) == digest for p, digest in durable.items()
                   if p.parts[:2] == ("lps", "attribution_acceptances"))
    else:
        assert sha256_file(original_review / "staging_state.json") == original_review_hash
    cli(root, "lfs.review_runner", "init", "--as-of", YEAR2, error="publication missing or stale")
    # The human confirms the original goal is complete (no future target),
    # while residual wealth and the existing monthly budget still remain
    # available for explicit annual redistribution.
    active = rows(intent)
    for row in active:
        if row["name"] == "Education":
            row["desired"] = "0"
    write_rows(intent, INTENT, active)
    if not discard_output:
        # The alternative recovery scenario retains the explicit
        # changed-input workspace rejection check.
        form_second(root, error="Analytical inputs changed")
        shutil.move(root / "output", archive / "output")
    # Premature closure must fail on the active residual in either case.
    write_rows(intent, INTENT, [r for r in active if r["name"] != "Education"])
    form_second(root, error="undeclared Purposes")
    write_rows(intent, INTENT, active)
    form_second(root)
    assert {r["as_of"] for r in rows(summary)} == {YEAR2}
    assert {r["purpose"] for r in rows(summary)} == {"Education", "Retirement"}
    assert all(r["primary_winner"] in ("X|X=1.0", "X|X=1.0000") for r in rows(summary))
    if discard_output:
        assert not (archive / "output").exists()
        assert not original_review.exists()
    else:
        assert sha256_file(archive / "output" / "purpose_staging" / AS_OF / "staging_state.json") == original_review_hash
    cli(root, "lts.runner", "--as-of", YEAR2, error="Reviewed capital as-of differs")
    cli(root, "lfs.review_runner", "init", "--as-of", YEAR2)
    assert approved_review.read_bytes() == first_review
    review = root / "output" / "purpose_staging" / YEAR2
    state = payload(review / "staging_state.json")
    assert {k: D(v) for k, v in state["working_capital"].items()} == {
        "Education": D(4800), "Retirement": D(12000)}
    assert D(state["initial_monthly_sip"]) == D(200)
    turn = root / "closure_turn.csv"
    turn.write_text(HEADER + "Education,0,0,,\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", YEAR2, "--input", turn)
    state = payload(review / "staging_state.json")
    assert D(str(state["pool_capital"])) == D(4800)
    assert D(str(state["pool_monthly_sip"])) == D(100)
    turn.write_text(HEADER + "Retirement,,,100,100\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", YEAR2, "--input", turn)
    cli(root, "lfs.review_runner", "commit", "--as-of", YEAR2)
    committed = payload(lfs / "reviewed_capital.json")
    assert {r["as_of"] for r in rows(approved_review)} == {YEAR2}
    assert committed["approved_purpose_review_sha256"] == sha256_file(approved_review)
    assert (archive / approved_review.name).read_bytes() == first_review
    assert {k: D(v) for k, v in committed["target_capital"].items()} == {
        "Education": D(0), "Retirement": D(16800)}
    # Even closed orders cannot silently be replaced by a new annual plan.
    cli(root, "lts.runner", "--as-of", YEAR2, error="reviewed and archived before replacing")
    assert transition.read_bytes() == old_orders
    assert {p.name: p.read_bytes() for p in lts.iterdir() if p.is_file()} == old_plan
    # Human has reviewed the completed orders and archived mapping/manifest.
    # Remove the active copies only after establishing their archival bytes.
    assert (archive / transition.name).read_bytes() == transition.read_bytes()
    assert (archive / mapping.name).read_bytes() == mapping.read_bytes()
    transition.unlink()
    mapping.unlink()
    before = (positions.read_bytes(), ledger.read_bytes())
    cli(root, "lts.runner", "--as-of", YEAR2)
    assert not payload(transition)["orders"]
    assert all(r["disposition"] == "RETAIN" and r["purpose"] == "Retirement"
               for r in rows(lts / "materialized_transition_slices.csv"))
    assert D(payload(lts / "manifest.json")["monthly_sip_total"]) == 200
    assert (positions.read_bytes(), ledger.read_bytes()) == before
    cli(root, "lps.runner", "--as-of", YEAR2, "--accept-retained", sha256_file(lts / "manifest.json"))
    book(root)
    assert ledger.read_bytes() == before[1]
    assert exact_purpose_capital_from_positions(positions) == {"Retirement": D(16800)}
    # Only now is the human free to remove the closed Purpose. Fresh MISSION
    # and FINAL use the new declared family without repeating GLOBAL.
    closing_intent = rows(intent)
    assert next(r for r in closing_intent if r["name"] == "Education")["monthly_plan"] in ("0", "0.00")
    write_rows(intent, INTENT, [r for r in closing_intent if r["name"] != "Education"])
    global_path = root / "output" / "stages" / "global_survivors.csv"
    global_hash = sha256_file(global_path)
    form_second(root, "--resume-from", "global")
    assert sha256_file(global_path) == global_hash
    assert [(r["purpose"], r["as_of"]) for r in rows(summary)] == [("Retirement", YEAR2)]
    publication = payload(lfs / "manifest.json")["final_publication"]
    assert set(publication["final_checkpoint_sha256"]) == {"Retirement"}
    assert {r["purpose"] for r in rows(archive / summary.name)} == {"Education", "Retirement"}
    assert (archive / transition.name).read_bytes() == old_orders
    assert (archive / "lts" / "tax_preflight_report.txt").read_bytes() == old_plan["tax_preflight_report.txt"]
    assert ledger.read_bytes() == before[1]
    # Prior committed review is stale after deliberate closure; a new
    # transition may not reuse it until another authorized review.
    cli(root, "lts.runner", "--as-of", YEAR2, error="Reviewed capital provenance mismatch")
