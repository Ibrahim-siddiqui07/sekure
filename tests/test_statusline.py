from pathlib import Path

from sekure import profile, state, statusline

BUILTIN = [Path(profile.__file__).parent / "presets"]


def test_unconfigured():
    assert statusline.render(None, state.State(), None, None) == "sekure ▸ not configured"


def test_full_line():
    p = profile.build_profile({"preset": "fortress"}, BUILTIN)
    line = statusline.render(p, state.State(step="verify"), 1.234, {"gitleaks": False, "rtk": True})
    assert line == "sekure ▸ fortress ▸ verify ▸ $1.23 ▸ degraded: gitleaks"


def test_off_and_idle():
    p = profile.build_profile({}, BUILTIN)
    assert statusline.render(p, state.State(off=True), None, None) == "sekure ▸ balanced ▸ idle ▸ OFF"


def test_cost_from_payload():
    assert statusline.cost_from({"cost": {"total_cost_usd": 0.5}}) == 0.5
    assert statusline.cost_from({}) is None
    assert statusline.cost_from({"cost": "weird"}) is None


def test_cwd_from_payload(tmp_path):
    assert statusline.cwd_from({"workspace": {"current_dir": str(tmp_path)}}) == tmp_path
    assert statusline.cwd_from({"cwd": str(tmp_path)}) == tmp_path
