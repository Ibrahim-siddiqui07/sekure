from sekure import state


def test_missing_state_is_default(tmp_path):
    assert state.read_state(tmp_path) == state.State()


def test_roundtrip(tmp_path):
    state.write_state(tmp_path, state.State(off=True, step="build"))
    assert state.read_state(tmp_path) == state.State(off=True, step="build")


def test_corrupt_state_is_default(tmp_path):
    (tmp_path / ".sekure").mkdir()
    (tmp_path / ".sekure" / "state.json").write_text("{nope")
    assert state.read_state(tmp_path) == state.State()


def test_is_off_env_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_OFF", "1")
    assert state.is_off(tmp_path)


def test_is_off_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    state.write_state(tmp_path, state.State(off=True))
    assert state.is_off(tmp_path)


def test_with_changes_returns_new_object():
    original = state.State()
    changed = original.with_changes(step="verify")
    assert original.step == "" and changed.step == "verify"
