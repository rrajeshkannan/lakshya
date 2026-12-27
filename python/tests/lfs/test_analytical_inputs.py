from pathlib import Path

import pandas as pd
import pytest

from lfs.mission.analytical_inputs import ensure_analytical_workspace

SCOPE = [{"isin": "X", "asset_class": "equity", "is_elss": "no", "formation_eligible": "yes"}]

def histories(value=100):
    return {"X": pd.DataFrame({"date":pd.to_datetime(["2026-09-01","2026-09-06"]), "nav":[99.0,float(value)]})}


def test_analytical_cache_reuses_only_same_input_contract(tmp_path):
    output=tmp_path/"output"
    root=output/"fingerprints"/"composition"
    first=ensure_analytical_workspace(output,root,histories(),as_of="2026-09-06",scope_rows=SCOPE)
    root.mkdir(parents=True)
    artifact=root/"X.json"
    artifact.write_text("retained expensive work")
    assert ensure_analytical_workspace(output,root,histories(),as_of="2026-09-06",scope_rows=SCOPE,resume=True)==first
    for nav,as_of in [(histories(101),"2026-09-06"),(histories(),"2026-09-07")]:
        with pytest.raises(ValueError,match="Analytical inputs changed"):
            ensure_analytical_workspace(output,root,nav,as_of=as_of,scope_rows=SCOPE)
        assert artifact.read_text()=="retained expensive work"
    with pytest.raises(ValueError,match="Analytical inputs changed"):
        ensure_analytical_workspace(output,root,histories(),as_of="2026-09-06",
                                    scope_rows=[dict(SCOPE[0], is_elss="yes")])
    assert artifact.read_text()=="retained expensive work"


def test_old_unbound_cache_cannot_be_reused_or_relabelled(tmp_path):
    output=tmp_path/"output"
    root=output/"fingerprints"/"composition"
    root.mkdir(parents=True)
    (root/"X.json").write_text("{}")
    with pytest.raises(ValueError,match="no matching input provenance"):
        ensure_analytical_workspace(output,root,histories(),as_of="2026-09-06",scope_rows=SCOPE)
