"""State JSON round-trips byte-identically."""

from __future__ import annotations

import json
from pathlib import Path

from field_os.state import load_json, save_json


def test_round_trip_is_byte_identical(tmp_path: Path):
    payload = [
        {"z": 1, "a": "hello", "nested": {"y": [3, 2, 1]}},
        {"z": 2, "a": "world"},
    ]
    p = tmp_path / "test.json"
    save_json(p, payload)
    first = p.read_bytes()
    loaded = load_json(p, default=None)
    save_json(p, loaded)
    second = p.read_bytes()
    assert first == second


def test_sorted_keys():
    # Also verify keys are sorted — stable diffs matter.
    payload = {"b": 1, "a": 2, "c": 3}
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        p = Path(f.name)
    try:
        save_json(p, payload)
        text = p.read_text()
        obj = json.loads(text)
        assert list(obj.keys()) == ["a", "b", "c"]
    finally:
        p.unlink(missing_ok=True)
