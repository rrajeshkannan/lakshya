import json
from lfs import runner
from core.hashing import sha256_file


def test_final_reuse_binds_horizon_input_and_every_output(tmp_path, monkeypatch):
    monkeypatch.setattr(runner,"OUTPUT_DIR",tmp_path)
    mission=tmp_path/"mission.csv"
    mission.write_text("composition\nX|X=1.0\n")
    for path in runner._final_output_paths("A").values():
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("verified")
    options={"as_of":"2026-09-06","purpose_horizon_years":7,
             "fingerprint_sha256":"fingerprint-digest","bootstrap_resamples":20,"bootstrap_seed":1}
    checkpoint=runner._checkpoint_path("A")
    runner._write_checkpoint(checkpoint,{"contract_version":runner.FINAL_CONTRACT_VERSION,
        "purpose":"A","mission_sha256":sha256_file(mission),**options,
        "artifact_hashes":{name:sha256_file(path) for name,path in runner._final_output_paths("A").items()}})
    assert runner._final_checkpoint_valid("A",mission,**options)
    assert not runner._final_checkpoint_valid("A",mission,**{**options,"purpose_horizon_years":5})
    assert not runner._final_checkpoint_valid("A",mission,**{**options,"fingerprint_sha256":"changed"})
    runner._final_output_paths("A")["summary"].write_text("altered")
    assert not runner._final_checkpoint_valid("A",mission,**options)
