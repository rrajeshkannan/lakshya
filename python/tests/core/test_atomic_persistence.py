import json

import pytest

from core.persistence import atomic_path, write_json_atomic, write_text_atomic


def test_atomic_writer_preserves_old_bytes_on_failure(tmp_path):
    path = tmp_path/"artifact.txt"
    write_text_atomic(path, "accepted")
    with pytest.raises(RuntimeError):
        with atomic_path(path) as temporary:
            temporary.write_text("incomplete")
            raise RuntimeError("interrupted")
    assert path.read_text() == "accepted"
    assert list(tmp_path.iterdir()) == [path]


def test_json_serialization_and_cleanup(tmp_path):
    path = tmp_path/"fingerprint.json"
    payload = {"name": "₹", "amount": 10}
    write_json_atomic(path, payload, ensure_ascii=False, separators=(",",":"))
    assert path.read_text() == json.dumps(payload, ensure_ascii=False, separators=(",",":"))+"\n"
    with pytest.raises(TypeError):
        write_json_atomic(path, {"bad": object()})
    assert json.loads(path.read_text()) == payload
    assert list(tmp_path.iterdir()) == [path]
