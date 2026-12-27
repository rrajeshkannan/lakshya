"""Date and scheme-name projection leaves canonical execution values intact."""
import csv
import io
import json

from lts.execution_artifacts import ExecutionArtifactContext


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_labeling_preserves_every_canonical_field_and_caches_names(tmp_path):
    nav = tmp_path / "X.json"
    nav.write_text(json.dumps({"isin": "X", "scheme_metadata": {"schemeName": "Fund X, Direct"}}))
    context = ExecutionArtifactContext("2026-09-06", tmp_path)
    raw = "order_id,source_isin,target_isin,units_to_redeem\nORD-001,Y,X,1.000\n"
    result = _rows(context.playbook(raw))[0]
    assert result["as_of"] == "2026-09-06"
    assert result["source_scheme_name"] == ""
    assert result["target_scheme_name"] == "Fund X, Direct"
    assert {key: result[key] for key in _rows(raw)[0]} == _rows(raw)[0]
    nav.unlink()
    funding = "investor,isin,investment_amount\nAmma,X,100.01\n"
    assert _rows(context.funding(funding)) == [{
        "as_of": "2026-09-06", "investor": "Amma", "isin": "X",
        "scheme_name": "Fund X, Direct", "investment_amount": "100.01",
    }]


def test_absent_malformed_or_mismatched_labels_do_not_block_export(tmp_path):
    (tmp_path / "A.json").write_text("invalid JSON")
    (tmp_path / "B.json").write_text(json.dumps({"isin": "OTHER", "scheme_metadata": {"schemeName": "Wrong"}}))
    (tmp_path / "C.json").write_text(json.dumps({"isin": "C", "scheme_metadata": {"scheme_name": "Fund C"}}))
    text = ExecutionArtifactContext("2026-09-06", tmp_path).funding(
        "isin,monthly_sip_amount\nA,1.00\nB,2.00\nC,3.00\nD,4.00\n")
    assert [row["scheme_name"] for row in _rows(text)] == ["", "", "Fund C", ""]
    assert [row["monthly_sip_amount"] for row in _rows(text)] == ["1.00", "2.00", "3.00", "4.00"]


def test_empty_playbook_still_has_context_columns(tmp_path):
    text = ExecutionArtifactContext("2026-09-06", tmp_path).playbook(
        "order_id,source_isin,target_isin\n")
    assert text == "as_of,order_id,source_isin,source_scheme_name,target_isin,target_scheme_name\n"
