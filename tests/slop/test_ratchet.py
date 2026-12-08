import os
import shutil

import pytest

from sekure import cli
from sekure.slop import diff, report, scan

from .helpers import commit_all, git, init_repo, write

RESIDUE = "# ... rest of the code unchanged\n"
BLOCK = "".join(f"total_{i} = compute(value_{i}, factor={i})\n" for i in range(10))


@pytest.fixture
def no_linters(tmp_path, monkeypatch):
    """Only git on PATH: ruff and biome are not measured, so the comment scanner and duplication decide."""
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(only_git))


@pytest.fixture
def repo(tmp_path, no_linters):
    root = init_repo(tmp_path / "repo")
    write(root, "legacy.py", "x = 1\n" + RESIDUE * 3)
    write(root, "clean.py", "y = 2\n")
    commit_all(root)
    return root


def worse(result):
    return [(w.path, w.signal, w.was, w.now) for w in result.worse]


def test_untouched_legacy_slop_is_not_blamed(repo):
    write(repo, "legacy.py", "x = 1\n" + RESIDUE * 3 + "z = 3\n")
    result = scan.ratchet(repo, [], "HEAD")
    assert result.files == ["legacy.py"] and worse(result) == []


def test_a_file_that_got_worse_fails_with_counts(repo):
    write(repo, "legacy.py", "x = 1\n" + RESIDUE * 4)
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("legacy.py", "chat-residue", 3, 4)]


def test_a_file_that_got_better_passes(repo):
    write(repo, "legacy.py", "x = 1\n" + RESIDUE)
    assert worse(scan.ratchet(repo, [], "HEAD")) == []


def test_an_untracked_new_file_is_compared_with_zero(repo):
    write(repo, "new.py", "n = 1  # noqa\n")
    result = scan.ratchet(repo, [], "HEAD")
    assert result.files == ["new.py"]
    assert worse(result) == [("new.py", "unexplained-suppression", 0, 1)]


def test_a_renamed_file_is_compared_with_its_old_self(repo):
    git(repo, "mv", "legacy.py", "renamed.py")
    assert worse(scan.ratchet(repo, [], "HEAD")) == []
    write(repo, "renamed.py", "x = 1\n" + RESIDUE * 3 + "# TODO: split\n")
    git(repo, "add", "-A")
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("renamed.py", "todo-marker", 0, 1)]


def test_committed_changes_since_base_count(repo):
    base = git(repo, "rev-parse", "HEAD").strip()
    write(repo, "clean.py", "y = 2\n" + RESIDUE)
    commit_all(repo)
    assert worse(scan.ratchet(repo, [], base)) == [("clean.py", "chat-residue", 0, 1)]


def test_deleted_files_are_ignored(repo):
    (repo / "legacy.py").unlink()
    result = scan.ratchet(repo, [], "HEAD")
    assert result.files == [] and worse(result) == []


def test_copying_an_existing_block_makes_the_new_file_worse(repo):
    write(repo, "helpers.py", BLOCK)
    commit_all(repo)
    write(repo, "copy.py", "w = 0\n" + BLOCK)
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("copy.py", "duplicated-block", 0, 1)]


def test_targets_limit_the_files(repo):
    write(repo, "a/new.py", RESIDUE)
    write(repo, "b/new.py", RESIDUE)
    assert [w.path for w in scan.ratchet(repo, [str(repo / "a")], "HEAD").worse] == ["a/new.py"]


def test_invalid_base_is_a_usage_error(repo):
    with pytest.raises(diff.DiffError):
        scan.ratchet(repo, [], "--output=x")


def test_base_side_is_never_written_into_the_repo(repo):
    write(repo, "legacy.py", "x = 1\n")
    scan.ratchet(repo, [], "HEAD")
    assert git(repo, "status", "--porcelain").split() == ["M", "legacy.py"]


def test_changed_files_maps_renames_and_untracked(repo):
    git(repo, "mv", "clean.py", "moved.py")
    write(repo, "legacy.py", "x = 2\n")
    write(repo, "fresh.py", "f = 1\n")
    sha = diff.resolve_base(repo, "HEAD")
    assert diff.changed_files(repo, sha) == {"legacy.py": "legacy.py", "moved.py": "clean.py", "fresh.py": None}
    assert diff.show(repo, sha, "clean.py") == "y = 2\n"
    assert diff.show(repo, sha, "nope.py") is None


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_real_ruff_on_both_sides(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", os.path.dirname(shutil.which("ruff")) + os.pathsep + os.environ["PATH"])
    root = init_repo(tmp_path / "repo")
    write(root, "pkg/a.py", "import os\nimport sys\n\nprint(sys.argv)\n")
    commit_all(root)
    write(root, "pkg/a.py", "import os\nimport sys\nimport json\n\nprint(sys.argv)\n")
    result = scan.ratchet(root, [], "HEAD")
    assert "ruff" not in result.not_measured
    assert worse(result) == [("pkg/a.py", "unused-code", 1, 2)]
    write(root, "pkg/a.py", "import sys\n\nprint(sys.argv)\n")
    assert worse(scan.ratchet(root, [], "HEAD")) == []


def test_cli_ratchet_exit_codes(repo, capsys):
    write(repo, "legacy.py", "x = 1\n" + RESIDUE)
    assert cli.main(["slop", "--root", str(repo), "--ratchet", "HEAD"]) == 2  # ruff is missing: can't gate
    captured = capsys.readouterr()
    assert "no changed file got worse" in captured.out
    assert "cannot gate: ruff not installed (run: sekure setup)" in captured.err
    assert cli.main(["slop", "--root", str(repo), "--ratchet", "HEAD", "--allow-unmeasured"]) == 0
    capsys.readouterr()
    write(repo, "new.py", RESIDUE)
    assert cli.main(["slop", "--root", str(repo), "--ratchet", "HEAD"]) == 1
    out = capsys.readouterr().out
    assert "new.py: chat-residue was 0 → now 1" in out
    assert "not measured: ruff" in out
    assert cli.main(["slop", "--root", str(repo), "--ratchet", "HEAD", "--json"]) == 1
    import json
    data = json.loads(capsys.readouterr().out)
    assert data["worse"] == [{"path": "new.py", "signal": "chat-residue", "was": 0, "now": 1}]


def test_cli_ratchet_and_diff_are_exclusive(repo):
    with pytest.raises(SystemExit) as exc:
        cli.main(["slop", "--root", str(repo), "--ratchet", "HEAD", "--diff", "HEAD"])
    assert exc.value.code == 2


def test_gaining_a_file_level_noqa_is_worse(repo):
    """Review case `noqa`: `# ruff: noqa` hid the new findings and the ratchet passed."""
    write(repo, "clean.py", "# ruff: noqa\nimport os\nimport sys\ndef f(a):\n    print(a)\n    return a\n")
    result = scan.ratchet(repo, [], "HEAD")
    assert [(w.path, w.signal, w.was, w.now) for w in result.worse] == [
        ("clean.py", "unexplained-suppression", 0, 1)]


def test_a_file_that_became_generated_is_worse(repo):
    """Review case `generated`: a "do not edit" header made the file vanish from the ratchet."""
    write(repo, "clean.py", "# Do not edit by hand without running make\nimport os\ndef g(b):\n    print(b)\n")
    result = scan.ratchet(repo, [], "HEAD")
    assert [(w.path, w.signal, w.was, w.now) for w in result.worse] == [("clean.py", "became-generated", 0, 1)]
    assert result.skipped == {"clean.py": "generated"}
    text = report.render_ratchet(result, "HEAD")
    assert "skipped (generated / too large / filtered): clean.py (generated)" in text


def test_skipped_files_are_named(repo, monkeypatch):
    from sekure.slop import files
    write(repo, "gen.py", "# @generated by protoc\nx = 1\n")
    write(repo, "big.py", "x = 1\n" * 50)
    monkeypatch.setattr(files, "MAX_FILE_BYTES", 200)
    result = scan.ratchet(repo, [], "HEAD")
    assert result.worse == []  # new files: nothing at base to have been
    assert result.skipped == {"big.py": "too large", "gen.py": "generated"}
    assert '"skipped"' in report.ratchet_json(result, "HEAD")


def test_an_unstaged_move_is_compared_with_its_old_self(repo):
    """Review case `move`: a plain `mv` looked like a new file blamed for legacy findings."""
    (repo / "legacy.py").rename(repo / "moved.py")
    result = scan.ratchet(repo, [], "HEAD")
    assert result.files == ["moved.py"] and worse(result) == []
    assert diff.changed_files(repo, diff.resolve_base(repo, "HEAD")) == {"moved.py": "legacy.py"}


def test_a_rename_with_heavy_edits_is_not_blamed_for_legacy_findings(repo):
    """Review case `rename`: below any similarity threshold, git sees a delete and an add. A new file's findings are
    offset by what deleted files had at base, so moving code never fails; adding to it still does."""
    git(repo, "mv", "legacy.py", "rewritten.py")
    body = "".join(f"value_{i} = transform(item_{i}, scale={i})\n" for i in range(12))
    write(repo, "rewritten.py", body + RESIDUE * 3)
    assert worse(scan.ratchet(repo, [], "HEAD")) == []
    write(repo, "rewritten.py", body + RESIDUE * 4)
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("rewritten.py", "chat-residue", 3, 4)]


def test_deleted_files_do_not_offset_findings_in_existing_files(repo):
    (repo / "legacy.py").unlink()
    write(repo, "clean.py", "y = 2\n" + RESIDUE)
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("clean.py", "chat-residue", 0, 1)]


def test_ratchet_reports_changed_languages_whose_linter_did_not_run(repo):
    write(repo, "legacy.py", "x = 1\n")
    assert scan.ratchet(repo, [], "HEAD").unmeasured == {"python": "ruff not installed (run: sekure setup)"}


def install_crashing_ruff(bin_dir, monkeypatch):
    """A fake ruff: exit 2 when any file it is given contains CRASH; else F401 on every `import os` line."""
    import sys
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "ruff"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "paths = sys.argv[sys.argv.index('--') + 1:]\n"
        "out = []\n"
        "for p in paths:\n"
        "    text = open(p).read()\n"
        "    if 'CRASH' in text:\n"
        "        sys.stderr.write('panic'); sys.exit(2)\n"
        "    out += [{'code': 'F401', 'filename': os.path.abspath(p), 'location': {'row': n, 'column': 1},\n"
        "             'message': 'm'} for n, line in enumerate(text.split('\\n'), 1) if line == 'import os']\n"
        "print(json.dumps(out)); sys.exit(1 if out else 0)\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def test_one_unreadable_base_file_does_not_disable_a_signal_everywhere(repo, tmp_path, monkeypatch):
    install_crashing_ruff(tmp_path / "crashbin", monkeypatch)
    write(repo, "a.py", "CRASH = 1\n")
    write(repo, "b.py", "x = 1\n")
    commit_all(repo)
    write(repo, "a.py", "import os\n")  # unreadable at base: not compared for ruff's signals
    write(repo, "b.py", "import os\n")
    result = scan.ratchet(repo, [], "HEAD")
    assert worse(result) == [("b.py", "unused-code", 0, 1)]


def test_a_changed_file_the_linter_cannot_check_now_blocks_the_gate(repo, tmp_path, monkeypatch, capsys):
    install_crashing_ruff(tmp_path / "crashbin", monkeypatch)
    write(repo, "a.py", "x = 1\n")
    write(repo, "b.py", "y = 1\n")
    commit_all(repo)
    write(repo, "a.py", "CRASH = 1\n")
    write(repo, "b.py", "y = 2\n")
    assert scan.ratchet(repo, [], "HEAD").unmeasured == {"a.py": "ruff could not check a.py"}
    args = ["slop", "--root", str(repo), "--ratchet", "HEAD"]
    assert cli.main(args) == 2
    assert "cannot gate: ruff could not check a.py" in capsys.readouterr().err
    assert cli.main([*args, "--allow-unmeasured"]) == 0
    capsys.readouterr()
    assert cli.main([*args, "--json", "--allow-unmeasured"]) == 0
    import json
    assert json.loads(capsys.readouterr().out)["unmeasured"] == {"a.py": "ruff could not check a.py"}


def test_diff_gate_blocks_on_a_changed_file_the_linter_cannot_check(repo, tmp_path, monkeypatch, capsys):
    install_crashing_ruff(tmp_path / "crashbin", monkeypatch)
    write(repo, "a.py", "x = 1\n")
    write(repo, "b.py", "y = 1\n")
    commit_all(repo)
    write(repo, "a.py", "CRASH = 1\n")
    write(repo, "b.py", "y = 2\n")
    args = ["slop", "--root", str(repo), "--diff", "HEAD", "--fail-under", "E"]
    assert cli.main(args) == 2
    assert "cannot gate: ruff could not check a.py" in capsys.readouterr().err
    assert cli.main([*args, "--allow-unmeasured"]) == 0


# --- deleted-file credit is by exact line, not by file (lead: unrelated files must not offset each other) ---

def test_deleting_sloppy_a_and_adding_unrelated_sloppy_b_fails(repo):
    write(repo, "a.py", "x = 1\n# TODO: alpha\n# TODO: beta\n")
    commit_all(repo)
    (repo / "a.py").unlink()
    write(repo, "b.py", "y = 2\n# TODO: gamma\n# TODO: delta\n")
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("b.py", "todo-marker", 0, 2)]


def test_only_a_shared_sloppy_line_carries_over(repo):
    write(repo, "a.py", "x = 1\n# TODO: alpha\n# TODO: beta\n")
    commit_all(repo)
    (repo / "a.py").unlink()
    write(repo, "b.py", "y = 2\n#   TODO:   alpha\n# TODO: gamma\n")  # whitespace-normalized match
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("b.py", "todo-marker", 1, 2)]


def test_a_carried_line_offsets_one_new_file_only(repo):
    write(repo, "a.py", "x = 1\n# TODO: alpha\n")
    commit_all(repo)
    (repo / "a.py").unlink()
    write(repo, "b.py", "y = 2\n# TODO: alpha\n")
    write(repo, "c.py", "z = 3\n# TODO: alpha\n")
    assert worse(scan.ratchet(repo, [], "HEAD")) == [("c.py", "todo-marker", 0, 1)]


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_reviewer_rename_with_heavy_edits_passes_with_real_ruff(tmp_path):
    """Review case `rename`: Jaccard 0.14 between the versions; the only shared line carries the F401."""
    root = init_repo(tmp_path / "repo")
    write(root, "old.py", "import os\ndef f(a):\n    return a\n")
    commit_all(root)
    git(root, "mv", "old.py", "new.py")
    write(root, "new.py", "import os\ndef g(b, c, d):\n    x = b + c\n    y = x * d\n    return y\n")
    assert worse(scan.ratchet(root, [], "HEAD")) == []
    write(root, "new.py", "import os\nimport sys\ndef g(b):\n    return b\n")
    assert worse(scan.ratchet(root, [], "HEAD")) == [("new.py", "unused-code", 1, 2)]
