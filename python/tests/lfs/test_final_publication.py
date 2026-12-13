import json
from pathlib import Path

import pytest

from core.hashing import sha256_file
from lfs.final.publication import publish_final_review, validate_final_review
from lfs.final.archival import archive_final_summaries
from lfs.layout import achievability_path, final_checkpoint_path, final_summary_path
from lps.purpose_capital import observe_purpose_capital
from test_purpose_capital_observation import fixture, T


def setup(tmp_path):
    data=tmp_path/"data"
    lps=data/"lps"
    lps.mkdir(parents=True)
    args,_,_=fixture(lps)
    args["nav_dir"].rename(data/"nav")
    args["nav_dir"]=data/"nav"
    lfs=data/"lfs"
    lfs.mkdir()
    intent=lfs/"purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,NA,,\nB,NA,,\n")
    obs=observe_purpose_capital(T,**args)
    manifest={"as_of":T.isoformat(),"purpose_inputs":{
        "contract_version":3,"as_of":T.isoformat(),"purpose_intent_sha256":sha256_file(intent),
        "capital_by_purpose":{k:str(v) for k,v in sorted(obs.capital.items())},
        "source_hashes":dict(sorted(obs.source_hashes.items()))}}
    (lfs/"manifest.json").write_text(json.dumps(manifest))
    (lfs/"purpose_summaries.csv").write_text("as_of,purpose,primary_winner\n2026-09-10,A,X|X=1.0\n2026-09-10,B,X|X=1.0\n")
    output=tmp_path/"output"
    for name in ("A","B"):
        for path,content in [(achievability_path(output,name),"composition,observed_upper_return\nX|X=1.0,0.1\n"),
                             (final_checkpoint_path(output,name),json.dumps({"purpose":name,"contract_version":"3"}))]:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(content)
    return data,output,args


def test_whole_family_publication_rejects_changed_positions_and_achievability(tmp_path):
    data,output,args=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    assert validate_final_review(data_dir=data,as_of=T.isoformat())
    p=achievability_path(output,"A")
    old=p.read_bytes()
    p.write_text("altered")
    with pytest.raises(ValueError,match="review evidence changed"):
        validate_final_review(data_dir=data,as_of=T.isoformat())
    p.write_bytes(old)
    book=args["positions_path"]
    text=book.read_text().replace(",A\n",",B\n")
    book.write_text(text)
    with pytest.raises(ValueError,match="changed since MISSION"):
        validate_final_review(data_dir=data,as_of=T.isoformat())


def test_partial_final_cannot_authorize_staging(tmp_path):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A"])
    with pytest.raises(ValueError,match="publication missing"):
        validate_final_review(data_dir=data,as_of=T.isoformat())


def test_whole_family_archive_drops_closed_purpose(tmp_path):
    data,output,_=setup(tmp_path)
    archive=data/"lfs"/"purpose_summaries.csv"
    archive.write_text(archive.read_text()+"2025-09-10,Closed,X|X=1.0\n")
    for name in ("A","B"):
        path=final_summary_path(output,name)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(f"purpose,primary_winner\n{name},X|X=1.0\n")
    archive_final_summaries(T.isoformat(),["A","B"],output_dir=output,archive_root=archive.parent,
                            final_contract_version="3",replace_existing=True)
    assert "Closed" not in archive.read_text()
