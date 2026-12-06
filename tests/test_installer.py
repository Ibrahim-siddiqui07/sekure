import json

from sekure import doctor, installer


def tools():
    return {
        "a": doctor.Tool("a", ("a", "--version"), (("brew", "install", "a"),), "MIT", (), ""),
        "b": doctor.Tool("b", ("b", "--version"), (("npm", "i", "-g", "b"), ("b", "install")), "MIT", (), ""),
    }


def test_install_plan_only_missing():
    probes = {"a": doctor.ProbeResult("a", True, "1.0", "/x/a"), "b": doctor.ProbeResult("b", False, "", "")}
    assert installer.install_plan(tools(), probes) == [("npm", "i", "-g", "b"), ("b", "install")]


def tools_with_download():
    reg = tools()
    reg["b"] = doctor.Tool("b", ("b", "--version"), (("npm", "i", "-g", "b"),), "MIT", (), "", ("b", "install"))
    return reg


def test_install_plan_adds_browser_download_without_chrome():
    probes = {"a": doctor.ProbeResult("a", True, "1.0", "/x/a"), "b": doctor.ProbeResult("b", False, "", "")}
    assert installer.install_plan(tools_with_download(), probes) == [("npm", "i", "-g", "b"), ("b", "install")]


def test_install_plan_skips_browser_download_with_chrome():
    probes = {"a": doctor.ProbeResult("a", True, "1.0", "/x/a"), "b": doctor.ProbeResult("b", False, "", "")}
    assert installer.install_plan(tools_with_download(), probes, chrome="/c/chrome") == [("npm", "i", "-g", "b")]


def test_registry_agent_browser_splits_download():
    tool = doctor.load_registry()["agent-browser"]
    assert tool.install == (("npm", "install", "-g", "agent-browser@0.45.0"),)
    assert tool.browser_download == ("agent-browser", "install")
    assert doctor.load_registry()["rtk"].browser_download == ()


def test_install_plan_never_uses_shell_pipes():
    for tool in doctor.load_registry().values():
        for step in tool.install:
            assert "|" not in step and "curl" not in step and "bash" not in step


def test_run_plan_stops_on_failure():
    calls = []

    def runner(argv):
        calls.append(argv)
        return 1

    assert installer.run_plan([("x",), ("y",)], runner) == ("x",)
    assert calls == [("x",)]


def test_statusline_merge_adds_when_absent(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "opus"}))
    change = installer.statusline_change(settings)
    data = json.loads(change.after)
    assert data["statusLine"] == installer.statusline_setting() and data["model"] == "opus"
    assert data["statusLine"]["command"].endswith('bin/sekure" statusline')


def test_statusline_merge_respects_existing(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"statusLine": {"type": "command", "command": "mine"}}))
    assert installer.statusline_change(settings) is None


def test_statusline_missing_file(tmp_path):
    change = installer.statusline_change(tmp_path / "settings.json")
    assert change.before is None and "statusLine" in change.after


def test_statusline_apply_refuses_symlinked_settings(tmp_path):
    import pytest
    from sekure import fsutil, onboard
    victim = tmp_path / "victim.json"
    victim.write_text("{}")
    claude = tmp_path / ".claude"
    claude.mkdir()
    (claude / "settings.json").symlink_to(victim)
    change = installer.statusline_change(claude / "settings.json")
    with pytest.raises(fsutil.UnsafePathError):
        onboard.apply_changes([change], change.path.parent)
    assert victim.read_text() == "{}"


import pytest as _pytest


@_pytest.mark.parametrize("content", ["[]", "3", '{"permissions": "x"}', '{"permissions": {"deny": [1]}}', '{"permissions": {"deny": {}}}'])
def test_statusline_wrong_shape_refused(tmp_path, content):
    from sekure import onboard
    settings = tmp_path / "settings.json"
    settings.write_text(content)
    with _pytest.raises(onboard.OnboardError, match="settings.json"):
        installer.statusline_change(settings)
    assert settings.read_text() == content
