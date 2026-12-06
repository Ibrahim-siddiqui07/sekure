import io
import json

from sekure import hook_entry, onboard
from sekure.tomlw import dumps


def run(fn, payload):
    out = io.StringIO()
    code = fn(io.StringIO(json.dumps(payload)), out)
    return code, out.getvalue()


def configure(root):
    doc = onboard.profile_document(onboard.Answers(), "0.1.0")
    (root / ".sekure").mkdir()
    (root / ".sekure/profile.toml").write_text(dumps(doc))


def test_session_start_unconfigured(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    code, out = run(hook_entry.session_start, {"cwd": str(tmp_path), "source": "startup"})
    data = json.loads(out)
    assert code == 0
    assert data["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "not configured" in data["hookSpecificOutput"]["additionalContext"]


def test_session_start_profile_error_is_reported(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    (tmp_path / ".sekure").mkdir()
    (tmp_path / ".sekure/profile.toml").write_text('preset = "nope"\n')
    _, out = run(hook_entry.session_start, {"cwd": str(tmp_path)})
    assert "profile error" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_session_start_garbage_stdin_never_crashes(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    out = io.StringIO()
    assert hook_entry.session_start(io.StringIO("not json"), out) == 0


def test_prompt_hint_match(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    configure(tmp_path)
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "there is a bug in login"})
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith("sekure: this request matches the `debug` skill") and "sekure:debug" in ctx


def test_prompt_hint_silent_when_off_or_unconfigured(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "bug"})
    assert out == ""
    configure(tmp_path)
    monkeypatch.setenv("SEKURE_OFF", "1")
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "bug"})
    assert out == ""


def test_statusline_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    configure(tmp_path)
    _, out = run(hook_entry.statusline, {"cwd": str(tmp_path), "cost": {"total_cost_usd": 2}})
    assert out.strip() == "sekure ▸ balanced ▸ idle ▸ $2.00"


def test_log_follows_sekure_home(tmp_path, monkeypatch):
    first, second = tmp_path / "one", tmp_path / "two"
    monkeypatch.setenv("SEKURE_HOME", str(first))
    hook_entry.session_start(io.StringIO("not json"), io.StringIO())
    monkeypatch.setenv("SEKURE_HOME", str(second))
    hook_entry.session_start(io.StringIO("not json"), io.StringIO())
    assert (first / "logs" / "hooks.log").is_file() and (second / "logs" / "hooks.log").is_file()


def test_statusline_prints_placeholder_when_rendering_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    configure(tmp_path)

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(hook_entry.statusline_mod, "render", boom)
    code, out = run(hook_entry.statusline, {"cwd": str(tmp_path)})
    assert code == 0 and out == "sekure ?\n"


def test_statusline_prints_placeholder_on_invalid_profile_and_garbage(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    (tmp_path / ".sekure").mkdir()
    (tmp_path / ".sekure/profile.toml").write_text("team = 'yes'\n")
    _, out = run(hook_entry.statusline, {"cwd": str(tmp_path)})
    assert out == "sekure ?\n"
    out = io.StringIO()
    assert hook_entry.statusline(io.StringIO("not json"), out) == 0
    assert out.getvalue() == "sekure ?\n"


def test_session_start_after_compact_resumes_step(tmp_path, skills_root, monkeypatch):
    from sekure import state
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    configure(tmp_path)
    state.write_state(tmp_path, state.State(step="verify"))
    _, out = run(hook_entry.session_start, {"cwd": str(tmp_path), "source": "compact"})
    assert "resume step: verify" in json.loads(out)["hookSpecificOutput"]["additionalContext"]
    _, out = run(hook_entry.session_start, {"cwd": str(tmp_path), "source": "startup"})
    assert "resume step" not in json.loads(out)["hookSpecificOutput"]["additionalContext"]
