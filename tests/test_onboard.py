import json
import tomllib
from pathlib import Path

import pytest

from sekure import onboard, profile

BUILTIN = [Path(profile.__file__).parent / "presets"]
CORE = "# Sekure core rules\n- rule one\n"


def answers(**over):
    base = dict(preset="balanced", priorities=["security", "speed"], critical_paths=["src/ledger/**"],
                team=False, vault=True, browser=False,
                stack={"languages": ["python"], "frameworks": [], "test": ["pytest"]})
    return onboard.Answers(**{**base, **over})


def plan(root, **over):
    return onboard.plan_changes(root, answers(**over), CORE, "0.1.0", BUILTIN)


def test_fresh_repo_creates_expected_files(tmp_path):
    changes = plan(tmp_path)
    names = {c.path.relative_to(tmp_path).as_posix() for c in changes}
    assert {".sekure/profile.toml", "AGENTS.md", "CLAUDE.md", "docs/brain/index.md",
            ".claude/settings.json"} <= names
    assert ".gitignore" not in names
    onboard.apply_changes(changes, tmp_path)
    prof = tomllib.loads((tmp_path / ".sekure/profile.toml").read_text())
    assert prof["preset"] == "balanced" and prof["features"]["browser"] is False
    assert "Skill(sekure:browser)" in json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]["deny"]
    assert (tmp_path / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert not (tmp_path / ".gitignore").exists()


def test_idempotent(tmp_path):
    onboard.apply_changes(plan(tmp_path), tmp_path)
    assert plan(tmp_path) == []


def test_preserves_existing_agents_md_and_replaces_block(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Mine\nkeep me\n")
    onboard.apply_changes(plan(tmp_path), tmp_path)
    first = (tmp_path / "AGENTS.md").read_text()
    assert first.startswith("# Mine\nkeep me\n") and onboard.BEGIN in first
    onboard.apply_changes(onboard.plan_changes(tmp_path, answers(), "# v2 rules\n", "0.1.0", BUILTIN), tmp_path)
    second = (tmp_path / "AGENTS.md").read_text()
    assert "v2 rules" in second and "rule one" not in second and second.count(onboard.BEGIN) == 1


def test_existing_claude_md_gets_import_appended(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# Project\n")
    onboard.apply_changes(plan(tmp_path), tmp_path)
    assert (tmp_path / "CLAUDE.md").read_text() == "# Project\n\n@AGENTS.md\n"


def test_settings_merge_preserves_existing(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(rm:*)"]}, "x": 1}))
    onboard.apply_changes(plan(tmp_path), tmp_path)
    data = json.loads((tmp_path / ".claude/settings.json").read_text())
    assert data["x"] == 1 and data["permissions"]["deny"] == ["Bash(rm:*)", "Skill(sekure:browser)"]


def test_retune_reenables_skill(tmp_path):
    onboard.apply_changes(plan(tmp_path, browser=False), tmp_path)
    onboard.apply_changes(plan(tmp_path, browser=True), tmp_path)
    deny = json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]["deny"]
    assert "Skill(sekure:browser)" not in deny


def test_invalid_settings_json_refuses(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text("{bad")
    with pytest.raises(onboard.OnboardError, match="settings.json"):
        plan(tmp_path)


def test_existing_vault_files_untouched(tmp_path):
    (tmp_path / "docs/brain").mkdir(parents=True)
    (tmp_path / "docs/brain/index.md").write_text("mine")
    onboard.apply_changes(plan(tmp_path), tmp_path)
    assert (tmp_path / "docs/brain/index.md").read_text() == "mine"


def test_no_vault_no_brain(tmp_path):
    names = {c.path.name for c in plan(tmp_path, vault=False)}
    assert "index.md" not in names


def test_invalid_answers_rejected(tmp_path):
    with pytest.raises(profile.ProfileError):
        plan(tmp_path, preset="nope")


def test_answers_from_json_validates_keys():
    with pytest.raises(onboard.OnboardError, match="unknown"):
        onboard.Answers.from_dict({"preset": "balanced", "hack": 1})


def test_render_diff_shows_paths(tmp_path):
    diff = onboard.render_diff(plan(tmp_path), tmp_path)
    assert "+++ .sekure/profile.toml" in diff and "+preset = \"balanced\"" in diff


def test_apply_refuses_symlinked_file(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("secret")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "AGENTS.md").symlink_to(victim)
    changes = onboard.plan_changes(repo, answers(), CORE, "0.1.0", BUILTIN)
    with pytest.raises(onboard.UnsafePathError):
        onboard.apply_changes(changes, repo)
    assert victim.read_text() == "secret"


def test_apply_refuses_symlinked_parent_dir(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".claude").symlink_to(elsewhere)
    changes = onboard.plan_changes(repo, answers(), CORE, "0.1.0", BUILTIN)
    with pytest.raises(onboard.UnsafePathError):
        onboard.apply_changes(changes, repo)
    assert list(elsewhere.iterdir()) == []


def test_apply_refuses_path_outside_root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    change = onboard.Change(tmp_path / "outside.txt", None, "pwn")
    with pytest.raises(onboard.UnsafePathError):
        onboard.apply_changes([change], repo)
    assert not (tmp_path / "outside.txt").exists()
