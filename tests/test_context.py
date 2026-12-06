from pathlib import Path

from sekure import context, profile, skills

BUILTIN = [Path(profile.__file__).parent / "presets"]


def make_profile(**raw):
    return profile.build_profile(raw, BUILTIN)


def test_unconfigured_nudges_onboarding(skills_root):
    text = context.render_session_context(None, skills.load_catalog(skills_root), None, False, "0.1.0")
    assert "not configured" in text and "onboard" in text


def test_configured_lists_preset_priorities_skills(skills_root):
    p = make_profile(sekure_version="0.1.0", preset="fortress", priorities=["security", "speed"])
    text = context.render_session_context(p, skills.load_catalog(skills_root), {"agent-browser": True}, False, "0.1.0")
    assert "preset fortress" in text and "security > speed" in text
    assert "build" in text and "debug" in text and "browser" in text
    assert "unavailable" not in text


def test_degraded_and_disabled_skills(skills_root):
    p = make_profile(sekure_version="0.1.0", features={"vault": True, "browser": True}, overrides={"skills.disabled": ["build"]})
    text = context.render_session_context(p, skills.load_catalog(skills_root), {"agent-browser": False}, False, "0.1.0")
    assert "browser (needs agent-browser)" in text
    assert " build" not in text.split("skills:")[1].split("\n")[0]


def test_off_version_mismatch_and_violations(skills_root):
    p = make_profile(sekure_version="0.0.9", overrides={"critical.model": "haiku"})
    text = context.render_session_context(p, skills.load_catalog(skills_root), None, True, "0.1.0")
    assert "OFF" in text
    assert "pins 0.0.9" in text
    assert "critical.model" in text
    assert "sekure doctor" in text


def test_stays_within_budget(skills_root):
    p = make_profile(sekure_version="0.1.0", critical_paths=[f"x{i}/**" for i in range(50)])
    text = context.render_session_context(p, skills.load_catalog(skills_root), None, True, "0.2.0")
    assert len(text) <= context.MAX_CHARS


def test_resume_step_line_after_compaction(skills_root):
    p = make_profile(sekure_version="0.1.0")
    text = context.render_session_context(p, skills.load_catalog(skills_root), {}, False, "0.1.0", resume_step="verify")
    assert "resume step: verify" in text
    plain = context.render_session_context(p, skills.load_catalog(skills_root), {}, False, "0.1.0")
    assert "resume step" not in plain
