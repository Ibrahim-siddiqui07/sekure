import json

import pytest

from sekure import migrate
from tests.migrate_fixtures import CFG, make_home, snapshot


def test_plan_contents(tmp_path):
    home = make_home(tmp_path)
    plan = migrate.build_plan(home, CFG)
    assert set(plan.plugin_changes) == {"everything-claude-code@ecc", "python-development@wf"}
    labels = {(src.name, label) for src, label in plan.moves}
    assert labels == {("rules", "rules"), ("strix-a", "library/strix-a"), ("strix-b", "library/strix-b")}
    assert plan.rules_tokens == 10 + 3  # ceil(40/4) + ceil(10/4)
    assert plan.plugin_skill_counts == {"everything-claude-code": 3, "python-development": 0}
    assert len(plan.settings_hash) == 16


def test_keepers_and_already_off_untouched(tmp_path):
    plan = migrate.build_plan(make_home(tmp_path), CFG)
    assert not any("superpowers" in p or "already-off" in p for p in plan.plugin_changes)
    assert not any(src.name == "graphify" for src, _ in plan.moves)


def test_build_plan_is_read_only(tmp_path):
    home = make_home(tmp_path)
    before = snapshot(home)
    migrate.build_plan(home, CFG)
    assert snapshot(home) == before


def test_symlinked_rules_dir_refused(tmp_path):
    home = make_home(tmp_path)
    real = tmp_path / "elsewhere"
    (home / ".claude" / "rules").rename(real)
    (home / ".claude" / "rules").symlink_to(real)
    with pytest.raises(migrate.MigrateError):
        migrate.build_plan(home, CFG)


@pytest.mark.parametrize("raw", ["{not json", "[1, 2]"])
def test_bad_settings_raise(tmp_path, raw):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_text(raw)
    with pytest.raises(migrate.MigrateError):
        migrate.build_plan(home, CFG)


def test_missing_settings_is_empty(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").unlink()
    plan = migrate.build_plan(home, CFG)
    assert plan.plugin_changes == ()
    assert plan.settings_hash == migrate.settings_hash(b"")


def test_non_dict_enabled_plugins_ignored(tmp_path):
    home = make_home(tmp_path)
    (home / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": ["x"]}))
    assert migrate.build_plan(home, CFG).plugin_changes == ()


def test_render_plan(tmp_path):
    plan = migrate.build_plan(make_home(tmp_path), CFG)
    text = migrate.render_plan(plan)
    assert f"plan hash: {plan.settings_hash}" in text
    assert "everything-claude-code@ecc" in text
    assert "library/strix-a" in text
    assert "13" in text and "everything-claude-code: 3" in text
