import os
import shutil
import subprocess

import pytest

from sekure.slop import runners

from .helpers import calls, install_fake_ruff, ruff_item, write


def test_rule_table_maps_every_selected_rule():
    assert runners.ruff_signal("F401") == ("unused-code", "A")
    assert runners.ruff_signal("ARG002") == ("unused-argument", "B")
    assert runners.ruff_signal("C901") == ("complexity", "B")
    assert runners.ruff_signal("S112") == ("swallowed-error", "A")
    assert runners.ruff_signal("BLE001") == ("broad-catch", "B")
    assert runners.ruff_signal("E722") == ("bare-except", "A")  # catches KeyboardInterrupt/SystemExit too
    assert runners.ruff_signal("TRY203") == ("useless-catch", "B")
    assert runners.ruff_signal("SIM105") is None  # dropped: style rewrite, double-counts S110
    assert runners.ruff_signal("E501") is None
    for rule in runners.RUFF_SELECT:
        assert runners.ruff_signal(rule if rule != "ARG" else "ARG001") is not None


def test_fake_ruff_findings_are_mapped_and_relative(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    src = write(root, "pkg/a.py", "import os\n")
    record = install_fake_ruff(tmp_path / "bin", monkeypatch, [
        ruff_item(src.resolve(), 1, "F401", "`os` imported but unused"),
        ruff_item(src.resolve(), 3, "E501"),  # not in the table: ignored
        {"code": None, "filename": str(src), "location": {"row": 1}, "message": "SyntaxError"},
        ruff_item(tmp_path / "elsewhere.py", 1, "F401"),  # outside the root: dropped
    ])
    run = runners.run_ruff(root, ["pkg/a.py"])
    assert run.measured and run.tool == "ruff"
    assert [(f.path, f.line, f.signal, f.tier, f.rule) for f in run.findings] == [
        ("pkg/a.py", 1, "unused-code", "A", "F401")]
    argv = calls(record)[0]
    assert argv[:3] == ["check", "--isolated", "--no-cache"]
    assert argv[argv.index("--") + 1:] == ["pkg/a.py"]
    assert "--output-format" in argv and argv[argv.index("--output-format") + 1] == "json"


def test_paths_starting_with_dash_stay_after_double_dash(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    write(root, "-rf.py", "x = 1\n")
    record = install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    assert runners.run_ruff(root, ["-rf.py"]).measured
    argv = calls(record)[0]
    assert argv[-2:] == ["--", "-rf.py"] and argv.count("--") == 1


def test_huge_path_lists_are_chunked(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    record = install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    monkeypatch.setattr(runners, "MAX_CHUNK_FILES", 3)
    rels = [f"f{i}.py" for i in range(8)]
    assert runners.run_ruff(root, rels).measured
    assert [c[c.index("--") + 1:] for c in calls(record)] == [rels[0:3], rels[3:6], rels[6:8]]


def test_chunks_respect_the_argv_byte_budget():
    rels = ["a" * 40 + f"{i}.py" for i in range(10)]
    chunks = runners.chunked(rels, max_files=100, max_bytes=100)
    assert [p for c in chunks for p in c] == rels and all(len(c) == 2 for c in chunks)


def test_missing_ruff_is_not_measured(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    run = runners.run_ruff(tmp_path, ["a.py"])
    assert not run.measured and "not installed" in run.error and run.findings == ()


@pytest.mark.parametrize("output,code", [("[]", 2), ("not json", 1), ('{"a": 1}', 1)])
def test_ruff_errors_are_not_measured(tmp_path, monkeypatch, output, code):
    install_fake_ruff(tmp_path / "bin", monkeypatch, output, exit_code=code)
    run = runners.run_ruff(tmp_path, ["a.py"])
    assert not run.measured and run.findings == ()


def test_ruff_timeout_is_not_measured(tmp_path, monkeypatch):
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)

    def slow(*_a, **_k):
        raise subprocess.TimeoutExpired("ruff", runners.TOOL_TIMEOUT_S)
    monkeypatch.setattr(runners.subprocess, "run", slow)
    run = runners.run_ruff(tmp_path, ["a.py"])
    assert not run.measured and "timed out" in run.error


def test_no_files_means_no_run(tmp_path, monkeypatch):
    record = install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    assert runners.run_ruff(tmp_path, []).measured
    assert not record.exists()


@pytest.mark.parametrize("rule,path,text,kept", [
    ("ARG001", "tests/test_a.py", "", False),  # pytest fixtures are injected by name
    ("ARG001", "src/a.py", "", True),
    ("T201", "src/cli.py", "def main():\n    print(1)\nif __name__ == \"__main__\":\n    main()\n", False),
    ("T201", "tests/test_a.py", "print(1)\n", False),
    ("T201", "src/lib.py", "def f():\n    print(1)\n", True),
    ("F401", "tests/test_a.py", "import os\n", True),
])
def test_keep_suppresses_known_false_positive_contexts(rule, path, text, kept):
    signal, tier = runners.ruff_signal(rule)
    finding = runners.Finding(path, 1, signal, tier, rule, "m")
    assert runners.keep(finding, runners.FileContext(text)) is kept


SAMPLE = '''import os


def f(a, b):
    try:
        x = 1
    except Exception:
        pass
    print(a)


def g(items=[]):
    try:
        return 1
    except:
        return 2


def h(items):
    for i in items:
        try:
            g(i)
        except Exception:
            continue
    try:
        g(1)
    except ValueError:
        raise
'''


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_real_ruff_integration(tmp_path):
    root = tmp_path / "repo"
    write(root, "pkg/sample.py", SAMPLE)
    write(root, "ruff.toml", "[lint]\nignore = ['F401', 'BLE001']\n")  # a repo config must not silence rules
    run = runners.run_ruff(root, ["pkg/sample.py"])
    assert run.measured, run.error
    got = sorted((f.line, f.rule) for f in run.findings)
    assert got == [(1, "F401"), (4, "ARG001"), (6, "F841"), (7, "BLE001"), (7, "S110"), (9, "T201"),
                   (12, "ARG001"), (12, "B006"), (15, "E722"), (23, "BLE001"), (23, "S112"), (27, "TRY203")]
    assert not (root / ".ruff_cache").exists()


def test_rule_tiers_match_the_signal_table():
    from sekure.slop.model import SIGNAL_TIERS
    for signal, tier in runners.RUFF_RULES.values():
        assert SIGNAL_TIERS[signal] == tier, signal


def test_keep_splits_each_file_once():
    """Review: 40k findings in a 280 KB file took 53 s when every finding re-split the text."""
    import time
    from sekure.slop.model import Finding
    n = 40_000
    context = runners.FileContext("let a;\n" * n)
    findings = [Finding("a.js", i + 1, "unused-code", "A", rule, "")
                for i in range(n) for rule in ("noUnusedVariables", "noConsole")]
    start = time.perf_counter()
    kept = [f for f in findings if runners.keep(f, context)]
    assert time.perf_counter() - start < 2.0
    assert len(kept) == 2 * n


def test_keep_line_numbers_ignore_unicode_line_breaks():
    """Only "\n" ends a line, as in every linter: \f, \x85 and U+2028 must not shift the line being checked."""
    from sekure.slop.model import Finding
    text = "x = 1  # page\x0cbreak   \x85\ntry { f() } catch (e) {}\n"
    assert runners.keep(Finding("a.js", 2, "swallowed-error", "A", "noEmptyBlockStatements", ""),
                        runners.FileContext(text))


def test_a_failing_chunk_is_retried_file_by_file(tmp_path, monkeypatch):
    """One file the tool can't read leaves only that file unmeasured, not the whole run."""
    import sys
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "ruff"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "paths = sys.argv[sys.argv.index('--') + 1:]\n"
        "if any('CRASH' in open(p).read() for p in paths): sys.exit(2)\n"
        "print(json.dumps([{'code': 'F401', 'filename': os.path.abspath(p), 'location': {'row': 1, 'column': 1},"
        " 'message': 'm'} for p in paths])); sys.exit(1)\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    write(tmp_path / "r", "a.py", "CRASH\n")
    write(tmp_path / "r", "b.py", "import os\n")
    run = runners.run_ruff(tmp_path / "r", ["a.py", "b.py"])
    assert run.measured and run.unmeasured_paths == ("a.py",)
    assert [(f.path, f.rule) for f in run.findings] == [("b.py", "F401")]
    only = runners.run_ruff(tmp_path / "r", ["a.py"])
    assert not only.measured and "exited 2" in only.error
