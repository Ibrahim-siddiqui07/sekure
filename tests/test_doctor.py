import json
import sys

from sekure import doctor


def fake_registry(tmp_path):
    script = tmp_path / "faketool"
    script.write_text(f"#!{sys.executable}\nprint('faketool version 2.4.1')\n")
    script.chmod(0o755)
    return {
        "faketool": doctor.Tool("faketool", (str(script), "--version"), ((),), "MIT", ("x",), ""),
        "ghost": doctor.Tool("ghost", ("definitely-not-installed-xyz", "--version"), ((),), "MIT", ("y",), ""),
    }


def test_load_registry_has_core_tools():
    reg = doctor.load_registry()
    assert {"rtk", "gitleaks", "semgrep", "ruff", "osv-scanner", "skillspector", "agent-browser"} <= set(reg)
    assert all(t.check and t.install and t.license for t in reg.values())


def test_probe_found_and_missing(tmp_path):
    results = doctor.probe_all(fake_registry(tmp_path))
    assert results["faketool"].ok and results["faketool"].version == "2.4.1"
    assert not results["ghost"].ok and results["ghost"].version == ""


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    results = doctor.probe_all(fake_registry(tmp_path))
    doctor.write_cache(results)
    cached = doctor.read_cache()
    assert cached == {"faketool": True, "ghost": False}
    assert "checked_at" in json.loads((tmp_path / "doctor.json").read_text())


def test_read_cache_missing_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    assert doctor.read_cache() is None


def test_npm_and_uv_installs_are_pinned():
    for tool in doctor.load_registry().values():
        for step in tool.install:
            if step[0] in ("npm", "uv"):
                # `name@1.2.3` or a scoped `@scope/name@1.2.3`; a bare `@scope/name` is unpinned.
                assert any("==" in arg or "@" in arg.lstrip("@") for arg in step[2:]), step


def test_missing_tools_helper():
    assert doctor.missing({"a": True, "b": False}, ("a", "b", "c")) == ("b",)
    assert doctor.missing(None, ("a",)) == ()


def test_write_cache_refuses_symlinked_cache(tmp_path, monkeypatch):
    import pytest
    from sekure import fsutil
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("SEKURE_HOME", str(home))
    victim = tmp_path / "victim.txt"
    victim.write_text("secret")
    (home / "doctor.json").symlink_to(victim)
    with pytest.raises(fsutil.UnsafePathError):
        doctor.write_cache({})
    assert victim.read_text() == "secret"


def test_toolcache_is_the_source_and_doctor_reexports():
    from sekure import toolcache
    assert doctor.read_cache is toolcache.read_cache and doctor.missing is toolcache.missing


def test_probe_timeout_allows_slow_starting_tools():
    # semgrep takes ~4s to print its version (longer on first run); a short timeout misreports it missing.
    assert doctor.PROBE_TIMEOUT_S >= 30
