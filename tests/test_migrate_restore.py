import os

import pytest

from sekure import migrate
from sekure import paths
from tests.migrate_fixtures import CFG, library_snapshot, make_home, snapshot
from tests.test_migrate_apply import ID, NOW


def applied(tmp_path):
    home = make_home(tmp_path)
    backups = tmp_path / "backups"
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    return home, backups


def test_round_trip_is_byte_identical(tmp_path):
    home = make_home(tmp_path)
    original = snapshot(home)
    backups = tmp_path / "backups"
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    assert snapshot(home) != original
    migrate.restore(ID, home, backups)
    assert snapshot(home) == original
    assert library_snapshot() == {}
    assert (home / ".claude" / "skills" / "strix-a").is_symlink()
    assert os.readlink(home / ".claude" / "skills" / "strix-b") == "../../.agents/skills/strix-b"


def test_restore_keeps_real_library_directory(tmp_path):
    home, backups = applied(tmp_path)
    entry = paths.sekure_home() / "library" / "skills" / "strix-a"
    entry.unlink()
    entry.mkdir()
    (entry / "mine.md").write_text("user data")
    migrate.restore(ID, home, backups)
    assert (entry / "mine.md").read_text() == "user data"
    assert (home / ".claude" / "skills" / "strix-a").is_symlink()


def test_conflict_without_force(tmp_path):
    home, backups = applied(tmp_path)
    (home / ".claude" / "rules").mkdir()
    (home / ".claude" / "rules" / "new.md").write_text("mine")
    with pytest.raises(migrate.MigrateError, match="exists"):
        migrate.restore(ID, home, backups)
    assert (backups / ID / "rules").exists()  # nothing was moved back
    assert not (home / ".claude" / "skills" / "strix-a").exists()


def test_force_displaces_conflict_without_deleting(tmp_path):
    home, backups = applied(tmp_path)
    (home / ".claude" / "rules").mkdir()
    (home / ".claude" / "rules" / "new.md").write_text("mine")
    migrate.restore(ID, home, backups, force=True)
    assert (home / ".claude" / "rules" / "b.md").exists()
    assert any((backups / ID / "displaced").rglob("new.md"))


@pytest.mark.parametrize("bad", ["../x", "x", "20261206T120000", "", "20261206T120000Z/.."])
def test_bad_id(tmp_path, bad):
    home, backups = applied(tmp_path)
    with pytest.raises(migrate.MigrateError, match="invalid backup id"):
        migrate.restore(bad, home, backups)


def test_unknown_backup(tmp_path):
    with pytest.raises(migrate.MigrateError, match="no such backup"):
        migrate.restore(ID, tmp_path / "home", tmp_path / "backups")


def test_restore_after_partial_apply(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    original = snapshot(home)
    backups = tmp_path / "backups"
    plan = migrate.build_plan(home, CFG)
    real_move = migrate._move

    def crash_on_last(src, dest):
        if "strix-b" in str(dest):
            raise OSError("power cut")
        real_move(src, dest)

    monkeypatch.setattr(migrate, "_move", crash_on_last)
    with pytest.raises(migrate.MigrateError):
        migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    monkeypatch.setattr(migrate, "_move", real_move)
    # partial state: rules and strix-a moved, strix-b and settings untouched
    assert not (home / ".claude" / "rules").exists()
    assert (home / ".claude" / "skills" / "strix-b").is_symlink()
    migrate.restore(ID, home, backups)
    assert snapshot(home) == original
    assert library_snapshot() == {}
    migrate.restore(ID, home, backups)  # idempotent
    assert snapshot(home) == original


def test_restore_settings_absent_originally(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").unlink()
    backups = tmp_path / "backups"
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    migrate.restore(ID, home, backups)
    assert not (home / ".claude" / "settings.json").exists()


def test_list_backups(tmp_path):
    backups = tmp_path / "backups"
    assert migrate.list_backups(backups) == []
    for name in ("20261206T120001Z", ID, "junk"):
        (backups / name).mkdir(parents=True)
    assert migrate.list_backups(backups) == [ID, "20261206T120001Z"]


def test_tampered_manifest_path_refused(tmp_path):
    home, backups = applied(tmp_path)
    manifest = backups / ID / "manifest.json"
    manifest.write_text(manifest.read_text().replace(str(home / ".claude" / "rules"), "/etc/rules"))
    with pytest.raises(migrate.MigrateError, match="outside"):
        migrate.restore(ID, home, backups)


def test_corrupt_manifest(tmp_path):
    home, backups = applied(tmp_path)
    (backups / ID / "manifest.json").write_text("{nope")
    with pytest.raises(migrate.MigrateError, match="corrupt"):
        migrate.restore(ID, home, backups)


def test_restore_refuses_settings_edited_after_apply(tmp_path):
    home, backups = applied(tmp_path)
    settings = home / ".claude" / "settings.json"
    settings.write_text('{"edited": "after apply"}')
    before = snapshot(home)
    with pytest.raises(migrate.MigrateError, match="settings.json"):
        migrate.restore(ID, home, backups)
    assert snapshot(home) == before  # nothing moved back either
    assert (backups / ID / "rules").exists()


def test_restore_force_displaces_edited_settings(tmp_path):
    home, backups = applied(tmp_path)
    original = (backups / ID / "settings.json.orig").read_bytes()
    settings = home / ".claude" / "settings.json"
    settings.write_text('{"edited": "after apply"}')
    migrate.restore(ID, home, backups, force=True)
    assert settings.read_bytes() == original
    displaced = list((backups / ID / "displaced").glob("settings.json.*"))
    assert len(displaced) == 1 and displaced[0].read_text() == '{"edited": "after apply"}'


def test_restore_refuses_edit_even_when_settings_were_not_rewritten(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_text('{"a":1}')  # no plugin changes -> not rewritten
    backups = tmp_path / "backups"
    plan = migrate.build_plan(home, CFG)
    migrate.apply_plan(plan, home, backups, plan.plan_hash, now=NOW)
    (home / ".claude" / "settings.json").write_text('{"a":2}')
    with pytest.raises(migrate.MigrateError, match="settings.json"):
        migrate.restore(ID, home, backups)
    assert (home / ".claude" / "settings.json").read_text() == '{"a":2}'


def _tamper(backups, old, new):
    manifest = backups / ID / "manifest.json"
    manifest.write_text(manifest.read_text().replace(old, new))


def test_dotdot_path_escaping_claude_refused(tmp_path):
    home, backups = applied(tmp_path)
    _tamper(backups, str(home / ".claude" / "rules"), str(home / ".claude" / ".." / "elsewhere"))
    with pytest.raises(migrate.MigrateError, match="outside"):
        migrate.restore(ID, home, backups)
    assert (backups / ID / "rules").exists()


def test_dotdot_inside_claude_is_normalised(tmp_path):
    home, backups = applied(tmp_path)
    _tamper(backups, str(home / ".claude" / "rules"), str(home / ".claude" / "skills" / ".." / "rules"))
    migrate.restore(ID, home, backups)
    assert (home / ".claude" / "rules" / "b.md").exists()


def test_claude_dir_itself_refused(tmp_path):
    home, backups = applied(tmp_path)
    _tamper(backups, str(home / ".claude" / "rules"), str(home / ".claude"))
    with pytest.raises(migrate.MigrateError, match="outside"):
        migrate.restore(ID, home, backups)


@pytest.mark.parametrize("label", ["library", "library/", "library/Bad_Name", "library/a/b", "other", "", "../rules", "library/.."])
def test_bad_move_labels_refused(tmp_path, label):
    home, backups = applied(tmp_path)
    _tamper(backups, '"to": "library/strix-a"', f'"to": "{label}"')
    with pytest.raises(migrate.MigrateError, match="label"):
        migrate.restore(ID, home, backups)


@pytest.mark.parametrize("mutate", [
    lambda m: m.update(moves="nope"),
    lambda m: m["moves"].append("junk"),
    lambda m: m["moves"][0].pop("from"),
    lambda m: m["moves"][0].update({"to": 5}),
    lambda m: m.pop("moves"),
])
def test_malformed_manifest_is_migrate_error(tmp_path, mutate):
    import json

    home, backups = applied(tmp_path)
    path = backups / ID / "manifest.json"
    manifest = json.loads(path.read_text())
    mutate(manifest)
    path.write_text(json.dumps(manifest))
    with pytest.raises(migrate.MigrateError):
        migrate.restore(ID, home, backups)
