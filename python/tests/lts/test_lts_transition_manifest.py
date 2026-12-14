import json
from datetime import date

from lts.runner import write_transition_manifest


def test_transition_manifest_inherits_lts_manifest_and_playbook_orders(tmp_path):
    lts_manifest = tmp_path / "manifest.json"
    lts_manifest.write_text(
        json.dumps({
            "as_of": "2026-09-06",
            "contract_version": 7,
            "artifacts": {"execution_playbook": "execution_playbook.csv"},
        }),
        encoding="utf-8",
    )
    playbook = tmp_path / "execution_playbook.csv"
    playbook.write_text(
        "source_investor,source_folio,source_isin,units_to_redeem,"
        "pct_of_folio_holding,target_investor,target_folio,target_isin,"
        "target_slice,purpose,execution_instruction\n"
        "Amma,F1,SRC,10.500,100.000000,Appanna,NEW_FOLIO_1,TGT,slice-1,Kutti,"
        "Redeem 10.500 units\n",
        encoding="utf-8",
    )
    destination = tmp_path / "transition_manifest.json"

    write_transition_manifest(
        lts_manifest_path=lts_manifest,
        playbook_path=playbook,
        destination=destination,
    )

    document = json.loads(destination.read_text(encoding="utf-8"))
    assert document["as_of"] == "2026-09-06"
    assert document["manifest_id"] == "MAN-2026-09-06-01"
    assert document["contract_version"] == 7
    assert document["orders"] == [{
        "order_id": "ORD-001",
        "source_investor": "Amma",
        "source_folio": "F1",
        "source_isin": "SRC",
        "units_to_redeem": "10.500",
        "target_investor": "Appanna",
        "target_folio": "NEW_FOLIO_1",
        "target_isin": "TGT",
        "target_slice": "slice-1",
        "purpose": "Kutti",
        "status": "PENDING",
        "settled_at": None,
    }]
    assert date.fromisoformat(document["as_of"]) == date(2026, 9, 6)


def test_export_cannot_reset_or_replace_existing_orders(tmp_path):
    import pytest
    lts = tmp_path/"manifest.json"
    lts.write_text(json.dumps({"as_of": "2026-09-06", "contract_version": 10}))
    playbook = tmp_path/"execution_playbook.csv"
    header = "source_investor,source_folio,source_isin,units_to_redeem,target_investor,target_folio,target_isin,target_slice,purpose\n"
    row = "Amma,F1,X,25,Appanna,NEW_FOLIO_1,Y,slice-1,B\n"
    playbook.write_text(header+row)
    dest = tmp_path/"transition_manifest.json"
    args = dict(lts_manifest_path=lts, playbook_path=playbook, destination=dest)
    write_transition_manifest(**args)
    payload = json.loads(dest.read_text())
    payload["orders"][0]["status"] = "FULFILLED"
    payload["orders"][0]["settled_at"] = "2026-09-07"
    dest.write_text(json.dumps(payload))
    before = dest.read_bytes()
    write_transition_manifest(**args)
    assert dest.read_bytes() == before
    playbook.write_text(header+row.replace(",25,", ",26,"))
    with pytest.raises(ValueError, match="reviewed and archived"):
        write_transition_manifest(**args)
    assert dest.read_bytes() == before


def test_early_manifest_preflight_protects_existing_proposal(tmp_path):
    from lts.runner import _existing_proposal_matches, _proposal_orders
    from io import StringIO
    import pytest
    header="order_id,source_investor,source_folio,source_isin,units_to_redeem,target_investor,target_folio,target_isin,target_slice,purpose\n"
    line="ORD-001,Amma,F1,X,25,Appanna,NEW_FOLIO_1,Y,slice-1,B\n"
    orders=_proposal_orders(StringIO(header+line))
    path=tmp_path/"transition_manifest.json"
    path.write_text(json.dumps({"as_of":"2026-09-06","contract_version":10,"orders":orders}))
    assert _existing_proposal_matches(path,"2026-09-06",10,orders)
    with pytest.raises(ValueError,match="reviewed and archived"):
        _existing_proposal_matches(path,"2026-09-06",10,_proposal_orders(StringIO(header+line.replace(",25,",",26,"))))
