import json
import shutil
from pathlib import Path

import pytest

from sekure.slop import runners, scan

from .helpers import calls, commit_all, init_repo, install_fake_tool, rdjson, write


def fake_biome(tmp_path, monkeypatch, output=None, exit_code=1):
    return install_fake_tool(tmp_path / "bin", monkeypatch, "biome", rdjson() if output is None else output, exit_code)


def test_rule_table():
    assert runners.biome_signal("lint/complexity/noUselessCatch") == ("useless-catch", "B")
    assert runners.biome_signal("lint/suspicious/noConsole") == ("debug-output", "A")
    assert runners.biome_signal("lint/suspicious/noShadow") == ("shadowing", "B")
    assert runners.biome_signal("lint/complexity/noExcessiveCognitiveComplexity") == ("complexity", "B")
    assert runners.biome_signal("lint/style/useConst") is None
    assert runners.biome_signal("fs/cantRead") is None and runners.biome_signal("parse") is None


def test_rule_tiers_match_the_signal_table():
    from sekure.slop.model import SIGNAL_TIERS
    for signal, tier in runners.BIOME_RULES.values():
        assert SIGNAL_TIERS[signal] == tier, signal


def test_packaged_config_enables_exactly_the_mapped_rules():
    config = json.loads(runners.biome_config_text())
    assert config["root"] is True and config["vcs"]["enabled"] is False
    assert config["formatter"]["enabled"] is False
    rules = config["linter"]["rules"]
    assert rules.pop("preset") == "none"
    enabled = {name for group in rules.values() for name in group}
    assert enabled == set(runners.BIOME_RULES)


def test_fake_biome_runs_from_a_sekure_owned_dir_with_absolute_paths(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    src = write(root, "web/-a.ts", "var x = 1;\n")
    record = fake_biome(tmp_path, monkeypatch, rdjson((src.resolve(), 1, "noVar"), (src.resolve(), 1, "fs/cantRead"),
                                                      (tmp_path / "elsewhere.ts", 1, "noVar")))
    run = runners.run_biome(root, ["web/-a.ts"])
    assert run.measured and run.tool == "biome"
    assert [(f.path, f.line, f.signal, f.rule) for f in run.findings] == [("web/-a.ts", 1, "footgun", "noVar")]
    entry = json.loads(record.read_text().splitlines()[0])
    argv = entry["argv"]
    assert argv[0] == "lint" and "--reporter=rdjson" in argv
    assert argv[argv.index("--") + 1:] == [str(root.resolve() / "web/-a.ts")]
    assert not Path(entry["cwd"]).resolve().is_relative_to(root.resolve())
    assert f"--config-path={entry['cwd']}" in argv or any(a.startswith("--config-path=") for a in argv)
    assert json.loads(entry["config"]) == json.loads(runners.biome_config_text())


def test_chunked_like_ruff(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    record = fake_biome(tmp_path, monkeypatch, exit_code=0)
    monkeypatch.setattr(runners, "MAX_CHUNK_FILES", 2)
    assert runners.run_biome(root, ["a.ts", "b.ts", "c.ts"]).measured
    assert len(calls(record)) == 2


def test_missing_biome_is_not_measured(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    run = runners.run_biome(tmp_path, ["a.ts"])
    assert not run.measured and "not installed" in run.error


@pytest.mark.parametrize("output,code", [(rdjson(), 2), ("not json", 1), ('{"diagnostics": 3}', 1), ("[]", 0)])
def test_biome_errors_are_not_measured(tmp_path, monkeypatch, output, code):
    fake_biome(tmp_path, monkeypatch, output, exit_code=code)
    run = runners.run_biome(tmp_path, ["a.ts"])
    assert not run.measured and run.findings == ()


@pytest.mark.parametrize("rule,path,text,kept", [
    ("noEmptyBlockStatements", "a.ts", "try { f(); } catch (e) {}\n", True),
    ("noEmptyBlockStatements", "a.ts", "function noop() {}\n", False),  # empty functions are often deliberate
    ("noUnusedVariables", "a.ts", "try { f(); } catch (e) {}\n", False),
    ("noUnusedVariables", "a.ts", "const unused = 1;\n", True),
    ("noConsole", "a.test.ts", "console.log(1);\n", False),
    ("noConsole", "bin/tool.js", "#!/usr/bin/env node\nconsole.log(1);\n", False),
    ("noConsole", "src/lib.ts", "export function f() {}\nconsole.log(1);\n", True),
])
def test_keep_for_biome_findings(rule, path, text, kept):
    line = text.count("\n")
    signal, tier = runners.biome_signal(f"lint/x/{rule}")
    assert runners.keep(runners.Finding(path, line, signal, tier, rule, "m"), runners.FileContext(text)) is kept


def test_scan_runs_biome_for_js_and_ts(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    src = write(root, "web/a.ts", "try { f(); } catch (e) {}\nfunction noop() {}\n")
    commit_all(root)
    fake_biome(tmp_path, monkeypatch, rdjson((src.resolve(), 1, "noEmptyBlockStatements"),
                                             (src.resolve(), 2, "noEmptyBlockStatements")))
    result = scan.scan(root, [])
    assert [(f.path, f.line, f.signal) for f in result.findings] == [("web/a.ts", 1, "swallowed-error")]
    assert result.measured == ["biome", "comments", "duplication", "handlers"]


SAMPLE_TS = """import { readFile } from "node:fs";
var x: any = 1;
export function f(a: number, b: number) {
  try { g(); } catch (e) { throw e; }
  try { g(); } catch (e) {}
  if (x == 1) { console.log(a); }
  const unused = 2;
  let y = 1;
  { let y = 2; g(y); }
  return y;
}
function g(_v?: number) {}
"""


@pytest.mark.skipif(shutil.which("biome") is None, reason="biome not installed")
def test_real_biome_ignores_repo_configs(tmp_path):
    root = tmp_path / "repo"
    write(root, "biome.json", '{"root": true, "linter": {"enabled": false}, "files": {"includes": ["!**"]}}\n')
    write(root, "sub/biome.json", '{"root": false, "linter": {"rules": {"suspicious": {"noConsole": "off"}}}}\n')
    write(root, "src/a.ts", SAMPLE_TS)
    write(root, "sub/b.ts", SAMPLE_TS)
    run = runners.run_biome(root, ["src/a.ts", "sub/b.ts"])
    assert run.measured, run.error
    for path in ("src/a.ts", "sub/b.ts"):
        got = sorted((f.line, f.rule) for f in run.findings if f.path == path)
        assert got == [(1, "noUnusedImports"), (2, "noExplicitAny"), (2, "noVar"), (3, "noUnusedFunctionParameters"),
                       (4, "noUselessCatch"), (5, "noEmptyBlockStatements"), (5, "noUnusedVariables"),
                       (6, "noConsole"), (6, "noDoubleEquals"), (7, "noUnusedVariables"), (9, "noShadow"),
                       (12, "noEmptyBlockStatements")], path
        context = runners.FileContext(SAMPLE_TS)
        kept = sorted((f.line, f.rule) for f in run.findings if f.path == path and runners.keep(f, context))
        assert (5, "noUnusedVariables") not in kept and (12, "noEmptyBlockStatements") not in kept
    assert sorted(p.name for p in root.rglob("*")) == ["a.ts", "b.ts", "biome.json", "biome.json", "src", "sub"]
