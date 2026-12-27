from datetime import date
from decimal import Decimal as D
import json

import pytest

from core.hashing import sha256_file
from lfs.purpose_staging.staging import initialize_staging, run_turn, commit_staging
from lps.attribution_promotion import promote_retained
from lps.position_persistence import read_positions
from lts.runner import run_lts_transition, persist_lts_artifacts, write_transition_manifest

AS_OF = date(2026, 9, 6)


def fixture(tmp_path, mixed=False):
    data = tmp_path / "data"
    lfs, lps = data / "lfs", data / "lps"
    lfs.mkdir(parents=True)
    lps.mkdir()
    intent = lfs / "purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,NA,,\nB,NA,,\n")
    positions = lps / "positions.csv"
    positions.write_text(
        "investor,folio,isin,units,nav,market_value,purpose\n"
        "Amma,F1,X,10,10,100,A\nAppanna,F2,Y,10,20,200,B\n"
        + ("Amma,F3,Z,10,10,100,A\n" if mixed else "")
    )
    tx = lps / "transactions.csv"
    tx.write_text("transaction_date,event_type,investor,folio,isin,units,amount,price,source_description\n"
                  "2020-01-01,Purchase,Amma,F1,X,10,100,10,initial\n"
                  "2020-01-01,Purchase,Appanna,F2,Y,10,200,20,initial\n"
                  + ("2020-01-01,Purchase,Amma,F3,Z,5,50,10,old\n2026-06-01,Purchase,Amma,F3,Z,5,50,10,recent\n" if mixed else ""))
    scope = lps / "funds_in_scope.csv"
    scope.write_text("isin,asset_class,is_elss,formation_eligible\nX,equity,no,yes\nY,equity,no,yes\nZ,equity,no,yes\n")
    summary = lfs / "purpose_summaries.csv"
    summary.write_text("as_of,purpose,primary_winner\n2026-09-06,A,X|X=1.0\n2026-09-06,B,Y|Y=1.0\n")
    initialize_staging(AS_OF.isoformat(), data_dir=data)
    turn = tmp_path / "turn.csv"
    turn.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,80,,,\nB,,,100,\n")
    run_turn(AS_OF.isoformat(), turn, data_dir=data)
    commit_staging(AS_OF.isoformat(), data_dir=data)
    result = run_lts_transition(purposes_path=intent, positions_path=positions, transactions_path=tx,
                                purpose_summaries_path=summary, fund_scope_path=scope, as_of=AS_OF)
    written = persist_lts_artifacts(result, as_of=AS_OF.isoformat(), lts_root=data/"lts",
                                    transactions_path=tx, fund_scope_path=scope)
    pending = write_transition_manifest(lts_manifest_path=written["manifest"], playbook_path=written["execution_playbook"],
                                        destination=lps/"transition_manifest.json")
    digest = sha256_file(written["manifest"])
    return data, positions, tx, pending, digest


def accept(data, digest):
    return promote_retained(data_root=data, as_of=AS_OF, accepted_manifest_sha256=digest)


def test_acceptance_promotes_two_slices_without_transactions_or_pending_order_changes(tmp_path):
    data, positions, tx, pending, digest = fixture(tmp_path)
    before, ledger, orders = positions.read_bytes(), tx.read_bytes(), pending.read_bytes()
    receipt = accept(data, digest)
    assert receipt["promoted_holdings"] == 2
    assert not receipt["deferred_holdings"]
    rows = read_positions(positions)
    assert {(r.id.slice, r.purpose, r.units) for r in rows if r.id.folio == "F1"} == {
        ("slice-1", "A", D(8)), ("slice-2", "B", D(2))}
    assert sum((r.market_value for r in rows), D(0)) == D(300)
    assert tx.read_bytes() == ledger and pending.read_bytes() == orders
    archive = data/"lps"/"attribution_acceptances"/digest
    assert (archive/"positions_before.csv").read_bytes() == before
    after = positions.read_bytes()
    assert accept(data, digest) == receipt and positions.read_bytes() == after
    # Simulate interruption after the durable acceptance record was published.
    positions.write_bytes(before)
    assert accept(data, digest) == receipt and positions.read_bytes() == after
    positions.write_bytes(after + b"\n")
    with pytest.raises(ValueError, match="changed since acceptance"):
        accept(data, digest)


def test_mixed_redemption_holding_remains_factual_until_settlement(tmp_path):
    data, positions, tx, pending, digest = fixture(tmp_path, mixed=True)
    old = [r for r in read_positions(positions) if r.id.folio == "F3"]
    receipt = accept(data, digest)
    assert receipt["deferred_holdings"] == [{"holding": ["Amma", "F3", "Z"], "reason": "pending_physical_redemption"}]
    assert [r for r in read_positions(positions) if r.id.folio == "F3"] == old
    assert sum((r.market_value for r in read_positions(positions)), D(0)) == D(400)


@pytest.mark.parametrize("source", ["positions", "transactions", "slices", "manifest"])
def test_stale_evidence_is_rejected_before_promotion(tmp_path, source):
    data, positions, tx, pending, digest = fixture(tmp_path)
    path = {"positions": positions, "transactions": tx,
            "slices": data/"lts"/"materialized_transition_slices.csv",
            "manifest": data/"lts"/"manifest.json"}[source]
    path.write_bytes(path.read_bytes() + b"\n")
    before = positions.read_bytes()
    with pytest.raises(ValueError):
        accept(data, digest)
    assert positions.read_bytes() == before
    assert not (data/"lps"/"attribution_acceptances"/digest).exists()
