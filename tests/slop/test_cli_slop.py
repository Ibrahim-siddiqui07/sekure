import json

import pytest

from sekure import cli

from .helpers import commit_all, init_repo, install_fake_ruff, write


def make_repo(tmp_path, monkeypatch, residue=True):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "x = 1\n" + ("# ... rest of the code unchanged\n" if residue else ""))
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    return root


def test_slop_text_report(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    assert cli.main(["slop", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "slop grade: B (uncalibrated)" in out and "a.py:2 chat-residue" in out


def test_slop_json_and_paths(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    monkeypatch.chdir(root)
    assert cli.main(["slop", "a.py", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["grade"] == "B" and data["files"] == 1 and data["scope"] == "repo"


def test_slop_diff_mode(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    write(root, "a.py", "x = 1\n# ... rest of the code unchanged\ny = 2\n")
    assert cli.main(["slop", "--root", str(root), "--diff", "HEAD", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["scope"] == "diff" and data["base"] == "HEAD" and data["findings"] == [] and data["grade"] == "A"


def test_slop_invalid_base_is_usage_error(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    assert cli.main(["slop", "--root", str(root), "--diff=--output=x"]) == 2
    assert "--diff needs a commit" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        cli.main(["slop", "--root", str(root), "--diff", "--output=x"])
    assert exc.value.code == 2
    assert cli.main(["slop", "--root", str(root), "--diff", "no-such-ref"]) == 2


def test_slop_fail_under(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    assert cli.main(["slop", "--root", str(root), "--fail-under", "B"]) == 0
    assert cli.main(["slop", "--root", str(root), "--fail-under", "A"]) == 1
    clean = make_repo(tmp_path / "clean", monkeypatch, residue=False)
    assert cli.main(["slop", "--root", str(clean), "--fail-under", "A"]) == 0


def test_slop_path_outside_root_is_usage_error(tmp_path, monkeypatch, capsys):
    root = make_repo(tmp_path, monkeypatch)
    assert cli.main(["slop", "--root", str(root), str(tmp_path)]) == 2
    assert "outside" in capsys.readouterr().err


def test_diff_gate_cannot_pass_without_the_linter(tmp_path, monkeypatch, capsys):
    """Review case `noruff`: with ruff missing, --diff --fail-under passed on code ruff would have failed."""
    root = make_repo(tmp_path, monkeypatch, residue=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    import shutil
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / "git").symlink_to(shutil.which("git") or "/usr/bin/git")
    write(root, "a.py", "import os\nx = 1\n")
    args = ["slop", "--root", str(root), "--diff", "HEAD", "--fail-under", "A"]
    assert cli.main(args) == 2
    assert "cannot gate: ruff not installed (run: sekure setup)" in capsys.readouterr().err
    assert cli.main([*args, "--allow-unmeasured"]) == 0
    assert cli.main(["slop", "--root", str(root), "--diff", "HEAD"]) == 0  # a plain report is not a gate
