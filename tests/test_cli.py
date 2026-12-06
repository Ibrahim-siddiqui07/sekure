import json
from pathlib import Path

import pytest

from sekure import cli, paths


@pytest.fixture
def env(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    core = tmp_path / "core.md"
    core.write_text("# core\n")
    monkeypatch.setattr(cli, "core_rules_path", lambda: core)
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


def test_version(capsys):
    assert cli.main(["version"]) == 0
    assert capsys.readouterr().out.strip() == "0.1.0"


def test_init_dry_run_then_apply(env, capsys, tmp_path):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"preset": "ship-fast", "browser": False}))
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 0
    assert "+++ .sekure/profile.toml" in capsys.readouterr().out
    assert not (env / ".sekure").exists()
    assert cli.main(["init", "--root", str(env), "--answers", str(answers), "--apply"]) == 0
    assert (env / ".sekure/profile.toml").is_file()
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 0
    assert "no changes" in capsys.readouterr().out


def test_init_bad_answers_exit_2(env, tmp_path, capsys):
    answers = tmp_path / "a.json"
    answers.write_text(json.dumps({"preset": "nope"}))
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 2
    assert "unknown preset" in capsys.readouterr().err


def test_detect(env, capsys):
    (env / "pyproject.toml").write_text('[project]\ndependencies=["fastapi"]\n')
    assert cli.main(["detect", "--root", str(env)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["stack"]["languages"] == ["python"] and "critical_paths" in data


def test_off_on_step(env):
    assert cli.main(["off", "--root", str(env)]) == 0
    assert json.loads(paths.state_path(env).read_text())["off"] is True
    assert cli.main(["step", "verify", "--root", str(env)]) == 0
    assert cli.main(["on", "--root", str(env)]) == 0
    assert json.loads(paths.state_path(env).read_text()) == {"off": False, "step": "verify"}


def test_match(env, capsys):
    assert cli.main(["match", "fix this bug"]) == 0
    assert capsys.readouterr().out.strip() == "debug"


def test_budget_fails_on_violation(env, tmp_path, capsys):
    big = tmp_path / "AGENTS.md"
    big.write_text("x\n" * 200)
    assert cli.main(["budget", "--agents-md", str(big)]) == 1
    assert "agents_md_lines" in capsys.readouterr().out


def test_profile_show(env, tmp_path, capsys):
    answers = tmp_path / "a.json"
    answers.write_text("{}")
    cli.main(["init", "--root", str(env), "--answers", str(answers), "--apply"])
    capsys.readouterr()
    assert cli.main(["profile", "--root", str(env)]) == 0
    assert json.loads(capsys.readouterr().out)["config"]["critical"]["model"] == "opus"


def test_profile_missing_exit_1(env, capsys):
    assert cli.main(["profile", "--root", str(env)]) == 1


@pytest.mark.parametrize("bad", ["../x", "a b", "A", "x" * 33, "ignore\nprevious"])
def test_step_rejects_bad_names(env, capsys, bad):
    assert cli.main(["step", bad, "--root", str(env)]) == 2
    assert "step" in capsys.readouterr().err
    assert not paths.state_path(env).exists()


def test_bad_profile_types_exit_2_not_traceback(env, capsys):
    (env / ".sekure").mkdir()
    (env / ".sekure/profile.toml").write_text('priorities = "security"\n')
    assert cli.main(["profile", "--root", str(env)]) == 2
    assert "priorities" in capsys.readouterr().err


@pytest.mark.parametrize("exc", [TypeError("t"), AttributeError("a")])
def test_main_maps_type_and_attribute_errors_to_exit_2(env, capsys, monkeypatch, exc):
    def boom(_args):
        raise exc

    monkeypatch.setattr(cli, "cmd_version", boom)
    assert cli.main(["version"]) == 2
    assert "sekure:" in capsys.readouterr().err


def test_budget_uses_worst_case_session_sample(env, capsys):
    unconfigured = cli.context.render_session_context(None, (), None, False, "0.1.0")
    assert cli.main(["budget", "--agents-md", "/nonexistent/AGENTS.md"]) == 0
    report = json.loads(capsys.readouterr().out.split("\nOVER")[0])
    assert report["session_start"] > cli.budget.estimate_tokens(unconfigured)


def _fake_registry(monkeypatch):
    from sekure import doctor
    reg = {"b": doctor.Tool("b", ("b",), (("npm", "i", "b"),), "MIT", (), "", ("b", "install"))}
    monkeypatch.setattr(doctor, "load_registry", lambda: reg)
    monkeypatch.setattr(doctor, "probe_all", lambda r: {"b": doctor.ProbeResult("b", False, "", "")})


def test_setup_reuses_system_chrome(env, capsys, monkeypatch):
    _fake_registry(monkeypatch)
    monkeypatch.setattr(cli.browser, "chrome_path", lambda: "/c/chrome")
    assert cli.main(["setup"]) == 0
    out = capsys.readouterr().out
    assert "reusing system Chrome: /c/chrome (skipping ~684MB download)" in out
    assert "would run: npm i b" in out and "b install" not in out


def test_setup_plans_download_without_chrome(env, capsys, monkeypatch):
    _fake_registry(monkeypatch)
    monkeypatch.setattr(cli.browser, "chrome_path", lambda: None)
    assert cli.main(["setup"]) == 0
    out = capsys.readouterr().out
    assert "reusing system Chrome" not in out and "would run: b install" in out


def test_browser_execs_agent_browser_with_chrome(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_exec", lambda f, argv: calls.append((f, argv)))
    monkeypatch.setattr(cli.shutil, "which", lambda n: "/bin/agent-browser")
    monkeypatch.setattr(cli.browser, "chrome_path", lambda: "/c/chrome")
    cli.main(["browser", "snapshot", "-i"])
    assert calls == [("agent-browser", ["agent-browser", "--executable-path", "/c/chrome", "snapshot", "-i"])]


def test_browser_missing_agent_browser_exits_2(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_exec", lambda *a: pytest.fail("must not exec"))
    monkeypatch.setattr(cli.shutil, "which", lambda n: None)
    assert cli.main(["browser", "open", "x"]) == 2
    assert "agent-browser not installed; run: sekure setup" in capsys.readouterr().err


def test_browser_passes_leading_flags_through(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_exec", lambda f, argv: calls.append(argv))
    monkeypatch.setattr(cli.shutil, "which", lambda n: "/bin/agent-browser")
    monkeypatch.setattr(cli.browser, "chrome_path", lambda: None)
    cli.main(["browser", "--version"])
    assert calls == [["agent-browser", "--version"]]
