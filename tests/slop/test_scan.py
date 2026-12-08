import shutil

import pytest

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
    assert result.measured == ["biome", "comments", "duplication", "handlers", "ruff"]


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
    assert result.grade is None  # no structural linter ran for any language: not measured, never a free A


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


def _only(tmp_path, monkeypatch, *names):
    """PATH holding just these tools (fake ruff from tmp_path/bin, plus git): biome stays missing."""
    import shutil
    only = tmp_path / "only"
    only.mkdir(exist_ok=True)
    for name in names:
        found = tmp_path / "bin" / name if (tmp_path / "bin" / name).exists() else shutil.which(name)
        (only / name).symlink_to(found)
    monkeypatch.setenv("PATH", str(only))


def test_a_large_unlinted_ts_file_does_not_dilute_python_findings(tmp_path, monkeypatch):
    findings_py = "".join(f"v_{i} = {i}\n" for i in range(300))
    root = init_repo(tmp_path / "repo")
    src = write(root, "a.py", findings_py)
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [ruff_item(src.resolve(), n, "F401") for n in range(1, 4)])
    _only(tmp_path, monkeypatch, "ruff", "git")
    alone = scan.scan(root, [])
    write(root, "big.ts", "".join(f"const c{i} = {i};\n" for i in range(5000)) + "// existing code here\n")
    mixed = scan.scan(root, [])
    assert "biome" in mixed.not_measured
    assert (mixed.grade, mixed.weighted_density) == (alone.grade, alone.weighted_density) == ("C", 10.0)
    assert mixed.languages["js"].grade is None and mixed.languages["python"].grade == "C"
    assert mixed.elapsed_s is not None and mixed.elapsed_s >= 0


SWALLOW = (
    "def f():\n"
    "    try:\n        g()\n    except Exception:\n        return None\n"          # 4: swallowed, BLE001 dropped
    "    try:\n        g()\n    except Exception:\n        cleanup()\n"            # 8: broad-catch
    "    try:\n        g()\n    except Exception:  # noqa: BLE001 - CLI boundary\n        pass\n"  # 12: suppressed
    "    try:\n        g()\n    except KeyError:\n        pass\n"                   # 16: narrow: nothing
    "    try:\n        g()\n    except:\n        cleanup()\n"                      # 20: bare-except, A
    "    try:\n        g()\n    except:\n        pass\n"                           # 24: swallowed, E722 dropped
)


def test_python_handlers_split_swallowed_from_broad(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    src = write(root, "a.py", SWALLOW)
    commit_all(root)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [ruff_item(src.resolve(), 4, "BLE001"),
                                                      ruff_item(src.resolve(), 8, "BLE001"),
                                                      ruff_item(src.resolve(), 20, "E722"),
                                                      ruff_item(src.resolve(), 24, "E722")])
    result = scan.scan(root, [])
    assert [(f.line, f.signal, f.tier) for f in result.findings] == [
        (4, "swallowed-error", "A"), (8, "broad-catch", "B"), (20, "bare-except", "A"), (24, "swallowed-error", "A")]


def test_js_catch_that_only_logs_is_swallowed(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.ts", "try { f(); } catch (e) { console.error(e); }\ntry { f(); } catch (e) { report(e); }\n")
    commit_all(root)
    install_fake_tool(tmp_path / "bin", monkeypatch, "biome", {"diagnostics": []}, exit_code=0)
    result = scan.scan(root, [])
    assert [(f.line, f.signal, f.tier) for f in result.findings] == [(1, "swallowed-error", "A")]


E2E_PY = '''def handler(items, unused):
    import os  # a module-level import repeated would be a redefinition (F811), not a second F401
    total = 0
    for item in items:
        try:
            total += process(item)
        except Exception:
            pass
    # increment the counter
    total += 1
    # Step 2: return the total
    print(total)
    # Initialize the cache
    cache = {}
    # ... rest of the code unchanged
    return cache  # noqa


def other(a, b, c, d, e, f, g):
    try:
        return a(b)
    except:
        return None
'''
E2E_TS = '''export function run(items: any[]) {
  try { work(items); } catch (e) {}
  try { work(items); } catch (e) { console.error(e); }
  // TODO: retry
  console.log(items);
  return items.length == 0;
}
'''


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_end_to_end_density_is_size_invariant(tmp_path):
    """A file concatenated with itself has twice the lines and twice the findings: the density must not move.
    Duplication is left out: by design it flags the second copy."""
    def run(copies, name):
        root = init_repo(tmp_path / name)
        write(root, "a.py", E2E_PY * 15 * copies)  # above the 200-line KLOC floor
        write(root, "web/a.ts", E2E_TS * 10 * copies)
        commit_all(root)
        return scan.scan(root, [])

    once, twice = run(1, "once"), run(2, "twice")
    assert once.graded_lines > 200
    counts = {s: st.count for s, st in once.signals.items() if s != "duplicated-block"}
    assert sum(counts.values()) >= 10
    assert {s: st.count for s, st in twice.signals.items() if s != "duplicated-block"} == {
        s: 2 * c for s, c in counts.items()}
    assert twice.graded_lines == 2 * once.graded_lines and twice.logical_lines == 2 * once.logical_lines

    def density(result):
        weight = sum(f.weight for f in result.findings if f.signal != "duplicated-block" and f.path.endswith(".py"))
        return weight / result.kloc

    assert density(twice) == pytest.approx(density(once))
