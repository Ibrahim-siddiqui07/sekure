import json
from datetime import datetime, timezone

import pytest

from sekure import migrate, paths
from tests.migrate_fixtures import CFG, make_home, snapshot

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
    assert migrate.apply_plan(plan, home, backups, plan.settings_hash, now=NOW) == ID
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
        migrate.apply_plan(plan, home, backups, plan.settings_hash, now=NOW)
    assert not backups.exists()


def test_library_collision_changes_nothing(setup):
    home, plan, backups = setup
    (paths.sekure_home() / "library" / "skills" / "strix-b").mkdir(parents=True)
    before = snapshot(home)
    with pytest.raises(migrate.MigrateError, match="already exists"):
        migrate.apply_plan(plan, home, backups, plan.settings_hash, now=NOW)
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
        migrate.apply_plan(plan, home, backups, plan.settings_hash, now=NOW)
    assert real.read_text() == before and (home / ".claude" / "rules").exists()


def test_backup_id_collision(setup):
    home, plan, backups = setup
    (backups / ID).mkdir(parents=True)
    with pytest.raises(migrate.MigrateError, match="exists"):
        migrate.apply_plan(plan, home, backups, plan.settings_hash, now=NOW)


def test_no_plugin_changes_leaves_settings_bytes(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_text('{"a":1}')
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, tmp_path / "b", plan.settings_hash, now=NOW)
    assert (home / ".claude" / "settings.json").read_text() == '{"a":1}'


def test_non_utf8_settings_refused(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_bytes('{"a":1}'.encode("utf-16"))
    with pytest.raises(migrate.MigrateError):
        migrate.build_plan(home, CFG)
