import tomllib

import pytest

from sekure.tomlw import dumps


def test_roundtrip_nested_tables():
    data = {
        "sekure_version": "0.1.0",
        "team": False,
        "priorities": ["security", "speed"],
        "stack": {"languages": ["python"], "frameworks": []},
        "overrides": {"review.sample_rate": 1.0, "panel.auto": "off"},
        "deep": {"a": {"b": 3}},
    }
    assert tomllib.loads(dumps(data)) == data


def test_escapes_strings():
    data = {"s": 'quote " backslash \\ newline \n unicode é'}
    assert tomllib.loads(dumps(data)) == data


def test_rejects_unsupported_types():
    with pytest.raises(TypeError):
        dumps({"x": object()})
