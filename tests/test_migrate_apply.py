import json
import os
from datetime import datetime, timezone

import pytest

from sekure import migrate, paths
from tests.migrate_fixtures import CFG, library_snapshot, make_home, snapshot

NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
ID = "20261206T120000Z"


@pytest.fixture
def setup(tmp_path):
    home = make_home(tmp_path)
    plan = migrate.build_plan(home, CFG)
    return home, plan, tmp_path / "backups"


def test_apply_happy_path(setup):
    home, plan, backups = setup
    target = (home / ".agents" / "skills" / "strix-a")
    assert migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW) == ID
    settings = json.loads((home / ".claude" / "settings.json").read_text())
    assert settings["enabledPlugins"] == {
        "everything-claude-code@ecc": False, "python-development@wf": False,
        "already-off@wf": False, "superpowers@x": True,
    }
    assert settings["other"] == {"keep": 1}
    assert (home / ".claude" / "settings.json").read_text().endswith("}\n")
    assert not (home / ".claude" / "rules").exists()
    assert (backups / ID / "rules" / "b.md").exists()
    moved = paths.sekure_home() / "library" / "skills" / "strix-a"
    assert moved.is_symlink() and moved.resolve() == target.resolve()
    assert (target / "SKILL.md").exists()
    assert (paths.sekure_home() / "library" / "skills" / "strix-b" / "SKILL.md").exists()
    assert not (home / ".claude" / "skills" / "strix-a").is_symlink()
    manifest = json.loads((backups / ID / "manifest.json").read_text())
    assert manifest["version"] == 1 and manifest["settings_hash"] == plan.settings_hash
    assert sorted(m["to"] for m in manifest["moves"]) == ["library/strix-a", "library/strix-b", "rules"]
    assert (backups / ID / "settings.json.orig").exists()


def test_hash_mismatch_changes_nothing(setup):
    home, plan, backups = setup
    before = snapshot(home)
    with pytest.raises(migrate.MigrateError, match="changed since plan"):
        migrate.apply_plan(plan, home, backups, "0" * 16, now=NOW)
    assert snapshot(home) == before and not backups.exists()


def test_settings_edited_after_plan(setup):
    home, plan, backups = setup
    (home / ".claude" / "settings.json").write_text("{}")
    with pytest.raises(migrate.MigrateError, match="changed since plan"):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert not backups.exists()


def test_library_collision_changes_nothing(setup):
    home, plan, backups = setup
    (paths.sekure_home() / "library" / "skills" / "strix-b").mkdir(parents=True)
    before = snapshot(home)
    with pytest.raises(migrate.MigrateError, match="already exists"):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert snapshot(home) == before and not backups.exists()


def test_symlinked_settings_refused(setup, tmp_path):
    home, plan, backups = setup
    real = tmp_path / "real.json"
    settings = home / ".claude" / "settings.json"
    real.write_text(settings.read_text())
    settings.unlink()
    settings.symlink_to(real)
    plan = migrate.build_plan(home, CFG)
    before = real.read_text()
    with pytest.raises(migrate.MigrateError, match="symlink"):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert real.read_text() == before and (home / ".claude" / "rules").exists()


def test_backup_id_collision(setup):
    home, plan, backups = setup
    (backups / ID).mkdir(parents=True)
    with pytest.raises(migrate.MigrateError, match="exists"):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)


def test_no_plugin_changes_leaves_settings_bytes(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_text('{"a":1}')
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, tmp_path / "b", plan.plan_hash, now=NOW)
    assert (home / ".claude" / "settings.json").read_text() == '{"a":1}'


def test_non_utf8_settings_refused(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_bytes('{"a":1}'.encode("utf-16"))
    with pytest.raises(migrate.MigrateError):
        migrate.build_plan(home, CFG)


def test_relative_link_still_resolves_after_move(setup):
    home, plan, backups = setup
    migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    lib = paths.sekure_home() / "library" / "skills"
    for name in ("strix-a", "strix-b"):
        assert (lib / name / "SKILL.md").is_file()
        assert (lib / name).is_symlink() and os.path.isabs(os.readlink(lib / name))
    real_b = (home / ".agents" / "skills" / "strix-b").resolve()
    assert (lib / "strix-b").resolve() == real_b
    # the ORIGINAL relative entry is kept unchanged in the backup
    assert os.readlink(backups / ID / "library" / "strix-b") == "../../.agents/skills/strix-b"
    manifest = json.loads((backups / ID / "manifest.json").read_text())
    assert all(m["created_link"] for m in manifest["moves"] if m["to"] != "rules")


def test_real_directory_moves_into_library(tmp_path):
    home = make_home(tmp_path)
    cfg = {**CFG, "library_skills": ["strix-a", "strix-b", "strix-c"]}
    (home / ".claude" / "skills" / "strix-c").mkdir()
    (home / ".claude" / "skills" / "strix-c" / "SKILL.md").write_text("c")
    plan = migrate.build_plan(home, cfg)
    migrate.apply_plan(plan, home, tmp_path / "b", plan.plan_hash, now=NOW)
    entry = paths.sekure_home() / "library" / "skills" / "strix-c"
    assert entry.is_dir() and not entry.is_symlink() and (entry / "SKILL.md").read_text() == "c"
    manifest = json.loads((tmp_path / "b" / ID / "manifest.json").read_text())
    flags = {m["to"]: m["created_link"] for m in manifest["moves"]}
    assert flags["library/strix-c"] is False and flags["library/strix-a"] is True


@pytest.mark.parametrize("mutate", ["rules_file", "rules_removed", "skill_link", "new_skill"])
def test_plan_hash_covers_moves(setup, mutate):
    home, plan, backups = setup
    claude = home / ".claude"
    if mutate == "rules_file":
        (claude / "rules" / "new.md").write_text("added after plan")
    elif mutate == "rules_removed":
        (claude / "rules" / "b.md").unlink()
    elif mutate == "skill_link":
        (claude / "skills" / "strix-b").unlink()
        (claude / "skills" / "strix-b").symlink_to(home / ".agents" / "skills" / "strix-a")
    else:
        (claude / "skills" / "strix-a").unlink()
    before = snapshot(home)
    with pytest.raises(migrate.MigrateError, match="changed since plan"):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert snapshot(home) == before and not backups.exists()


def test_plan_hash_is_stable_and_distinct_from_settings_hash(setup):
    home, plan, _ = setup
    assert migrate.build_plan(home, CFG).plan_hash == plan.plan_hash
    assert len(plan.plan_hash) == 16 and plan.plan_hash != plan.settings_hash


def test_failed_move_reports_restore_command(setup, monkeypatch):
    home, plan, backups = setup
    original = snapshot(home)
    real_move = migrate._move

    def flaky(src, dest):
        if "strix-b" in str(dest):
            raise OSError("disk full")
        real_move(src, dest)

    monkeypatch.setattr(migrate, "_move", flaky)
    with pytest.raises(migrate.MigrateError) as err:
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert ID in str(err.value) and f"sekure migrate restore {ID}" in str(err.value)
    assert "disk full" in str(err.value)
    monkeypatch.setattr(migrate, "_move", real_move)
    migrate.restore(ID, home, backups)
    assert snapshot(home) == original and library_snapshot() == {}


def test_settings_changed_just_before_write_refused(setup, monkeypatch):
    home, plan, backups = setup
    settings = home / ".claude" / "settings.json"
    real_text = migrate._disabled_settings_text

    def racing(data, plugins):
        text = real_text(data, plugins)
        settings.write_text('{"edited": "meanwhile"}')
        return text

    monkeypatch.setattr(migrate, "_disabled_settings_text", racing)
    with pytest.raises(migrate.MigrateError, match="settings.json changed") as err:
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert settings.read_text() == '{"edited": "meanwhile"}'
    assert f"sekure migrate restore {ID}" in str(err.value)
