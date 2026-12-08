from sekure.slop import scan

from .helpers import commit_all, git, init_repo, install_fake_ruff, install_fake_tool, ruff_item, write

BASE_PY = "import os\n\n\ndef f(a):\n    return a\n"


def test_repo_scan_combines_ruff_and_comments(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    src = write(root, "pkg/a.py", BASE_PY + "# ... rest of the code unchanged\n")
    write(root, "web/b.ts", "const x = 1;\n")
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [ruff_item(src.resolve(), 1, "F401")])
    install_fake_tool(tmp_path / "bin", monkeypatch, "biome", {"diagnostics": []}, exit_code=0)
    result = scan.scan(root, [])
    assert result.files == 2
    assert result.logical_lines == 4  # import, def, return, const
    assert [(f.path, f.line, f.signal) for f in result.findings] == [
        ("pkg/a.py", 1, "unused-code"), ("pkg/a.py", 6, "chat-residue")]
    assert result.measured == ["biome", "comments", "duplication", "ruff"]


def test_ruff_findings_are_filtered_by_context(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    test_file = write(root, "tests/test_a.py", "def test_x(tmp_path):\n    print(1)\n")
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [ruff_item(test_file.resolve(), 1, "ARG001"),
                                                      ruff_item(test_file.resolve(), 2, "T201")])
    assert scan.scan(root, []).findings == []


def test_missing_ruff_is_reported_not_measured(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "x = 1\n")
    commit_all(root)
    empty = tmp_path / "empty"
    empty.mkdir()
    git_dir = tmp_path / "gitonly"
    git_dir.mkdir()
    import shutil
    (git_dir / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(git_dir))
    result = scan.scan(root, [])
    assert "ruff" in result.not_measured and not result.signals["unused-code"].measured
    assert result.grade == "A"  # graded on what ran, with the coverage listed


def test_no_python_files_means_ruff_is_not_needed(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.ts", "const x = 1;\n")
    commit_all(root)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    result = scan.scan(root, [])
    assert "ruff" not in result.not_measured and "ruff" not in result.measured
    assert result.not_measured == {"biome": "biome not installed (run: sekure setup)"}


def test_diff_mode_counts_changed_lines_only(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", BASE_PY + "# ... rest of the code unchanged\n")
    write(root, "gone.py", "import sys\n")
    commit_all(root)
    src = write(root, "a.py", BASE_PY + "# ... rest of the code unchanged\nb = 2\n# existing code here\n")
    new = write(root, "new.py", "import json\nvalue = 1\n")
    (root / "gone.py").unlink()
    install_fake_ruff(tmp_path / "bin", monkeypatch, [
        ruff_item(src.resolve(), 1, "F401"),  # unchanged line: dropped
        ruff_item(new.resolve(), 1, "F401"),  # untracked: whole file counts
    ])
    result = scan.scan(root, [], base="HEAD")
    assert result.files == 2
    assert result.logical_lines == 3  # b = 2, and both lines of new.py
    assert [(f.path, f.line, f.signal) for f in result.findings] == [
        ("a.py", 8, "chat-residue"), ("new.py", 1, "unused-code")]


def test_diff_mode_respects_targets_and_skips_deletion_only_files(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a/one.py", "x = 1\ny = 2\n")
    write(root, "b/two.py", "x = 1\n")
    commit_all(root)
    write(root, "a/one.py", "x = 1\n")
    write(root, "b/two.py", "x = 1\nz = 3\n")
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    assert scan.scan(root, [str(root / "a")], base="HEAD").files == 0
    assert scan.scan(root, [str(root / "b")], base="HEAD").files == 1


def test_diff_on_a_clean_tree_has_nothing_to_scan(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "x = 1\n")
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    result = scan.scan(root, [], base="HEAD")
    assert result.grade is None and result.files == 0
    assert git(root, "status", "--porcelain") == ""  # the scan wrote nothing into the repo


BLOCK = "".join(f"total_{i} = compute(value_{i}, factor={i})\n" for i in range(10))


def test_diff_mode_finds_a_copy_of_unchanged_code(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "helpers.py", BLOCK)
    commit_all(root)
    write(root, "copy.py", "w = 0\n" + BLOCK)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    result = scan.scan(root, [], base="HEAD")
    assert [(f.path, f.line, f.signal) for f in result.findings] == [("copy.py", 2, "duplicated-block")]
    assert "another copy at helpers.py:1" in result.findings[0].message


def test_diff_mode_reports_a_block_at_its_first_changed_line(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", BLOCK)
    write(root, "b.py", BLOCK.replace("total_9", "other_9"))
    commit_all(root)
    write(root, "b.py", BLOCK)  # line 10 now completes the copy
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    assert [(f.path, f.line) for f in scan.scan(root, [], base="HEAD").findings] == [("b.py", 10)]


def test_duplication_over_the_cap_is_not_measured(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", BLOCK)
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    monkeypatch.setattr("sekure.slop.dupes.MAX_LINES", 5)
    result = scan.scan(root, [])
    assert "duplication" in result.not_measured and not result.signals["duplicated-block"].measured
