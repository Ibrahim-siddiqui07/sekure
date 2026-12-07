import json

import pytest

from sekure import cli, library, migrate, paths
from tests.migrate_fixtures import CFG, make_home, snapshot


@pytest.fixture
def fake(tmp_path, monkeypatch):
    home = make_home(tmp_path)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(migrate, "load_config", lambda stage="1": CFG)
    return home


def plan_hash(capsys):
    assert cli.main(["migrate", "plan"]) == 0
    out = capsys.readouterr().out
    return out.rsplit("plan hash: ", 1)[1].strip()


def test_plan_prints_and_is_read_only(fake, capsys):
    before = snapshot(fake)
    h = plan_hash(capsys)
    assert len(h) == 16 and snapshot(fake) == before


def test_apply_list_restore_cycle(fake, capsys):
    original = snapshot(fake)
    h = plan_hash(capsys)
    assert cli.main(["migrate", "apply", "--plan-hash", h]) == 0
    out = capsys.readouterr().out
    backup_id = out.split("backup ")[1].split()[0]
    assert f"sekure migrate restore {backup_id}" in out
    assert cli.main(["migrate", "list"]) == 0
    assert backup_id in capsys.readouterr().out
    assert cli.main(["migrate", "restore", backup_id]) == 0
    # the backups dir lives under SEKURE_HOME, outside the fake home
    assert snapshot(fake) == original


def test_apply_wrong_hash_exits_2(fake, capsys):
    before = snapshot(fake)
    assert cli.main(["migrate", "apply", "--plan-hash", "0" * 16]) == 2
    assert "changed since plan" in capsys.readouterr().err
    assert snapshot(fake) == before


def test_apply_requires_hash(fake):
    with pytest.raises(SystemExit):
        cli.main(["migrate", "apply"])


def test_restore_bad_id_exits_2(fake, capsys):
    assert cli.main(["migrate", "restore", "../x"]) == 2
    assert "invalid backup id" in capsys.readouterr().err


def test_restore_conflict_and_force(fake, capsys):
    h = plan_hash(capsys)
    cli.main(["migrate", "apply", "--plan-hash", h])
    backup_id = capsys.readouterr().out.split("backup ")[1].split()[0]
    (fake / ".claude" / "rules").mkdir()
    assert cli.main(["migrate", "restore", backup_id]) == 2
    assert cli.main(["migrate", "restore", backup_id, "--force"]) == 0


def test_list_empty(fake, capsys):
    assert cli.main(["migrate", "list"]) == 0
    assert "no backups" in capsys.readouterr().out


def test_skills_enable_list_disable(tmp_path, capsys):
    (library.library_dir() / "strix-a").mkdir(parents=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    assert cli.main(["skills", "list", "--root", str(repo)]) == 0
    assert "strix-a" in capsys.readouterr().out
    assert cli.main(["skills", "enable", "strix-a", "--root", str(repo)]) == 0
    assert (repo / ".claude" / "skills" / "strix-a").is_symlink()
    assert cli.main(["skills", "list", "--root", str(repo)]) == 0
    assert "strix-a (enabled)" in capsys.readouterr().out
    assert cli.main(["skills", "disable", "strix-a", "--root", str(repo)]) == 0
    assert not (repo / ".claude" / "skills" / "strix-a").exists()


def test_skills_errors_exit_2(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    assert cli.main(["skills", "enable", "nope", "--root", str(repo)]) == 2
    assert cli.main(["skills", "disable", "nope", "--root", str(repo)]) == 2
    assert "not in the library" in capsys.readouterr().err
