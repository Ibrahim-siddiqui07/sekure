import json

import pytest

from sekure import cli, migrate
from tests.migrate_fixtures import make_home, snapshot

STAGE2 = {"disable_plugins": ["superpowers", "context-mode"]}


def test_stage2_config_disables_superpowers_and_context_mode_only():
    cfg = migrate.load_config("2")
    assert sorted(cfg["disable_plugins"]) == ["context-mode", "superpowers"]
    assert not cfg.get("library_skills") and not cfg.get("archive_rules_dir")


def test_unknown_stage_rejected():
    with pytest.raises(migrate.MigrateError, match="unknown stage"):
        migrate.load_config("9")


def test_stage2_plan_only_touches_plugins(tmp_path):
    home = make_home(tmp_path)
    plan = migrate.build_plan(home, STAGE2)
    assert plan.plugin_changes == ("superpowers@x",)
    assert plan.moves == ()


def test_cli_stage2_apply_and_restore(tmp_path, monkeypatch, capsys):
    home = make_home(tmp_path)
    monkeypatch.setenv("HOME", str(home))
    before = snapshot(home)
    assert cli.main(["migrate", "plan", "--stage", "2"]) == 0
    h = capsys.readouterr().out.rsplit("plan hash: ", 1)[1].strip()
    assert cli.main(["migrate", "apply", "--stage", "2", "--plan-hash", h]) == 0
    settings = json.loads((home / ".claude" / "settings.json").read_text())
    assert settings["enabledPlugins"]["superpowers@x"] is False
    assert (home / ".claude" / "rules").is_dir()  # stage 2 never moves files
    backup_id = capsys.readouterr().out.split("backup ", 1)[1].split()[0]
    assert cli.main(["migrate", "restore", backup_id]) == 0
    assert snapshot(home) == before
