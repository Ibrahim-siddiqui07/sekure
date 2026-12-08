"""External linters run by subprocess: argv lists only (no shell), `--` before paths, a timeout, chunked paths."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from typing import Callable

from .files import is_script, is_test_path
from .model import Finding, ToolRun

TOOL_TIMEOUT_S = 60
MAX_CHUNK_FILES = 500
MAX_CHUNK_BYTES = 100_000  # far under ARG_MAX on macOS (1 MiB) and Linux
MAX_COMPLEXITY = 15  # cyclomatic (C901); ruff has no cognitive-complexity rule

# rule (or rule prefix) -> (signal, tier). SIM105 is left out: it suggests a rewrite, fires on narrow intentional
# `except KeyError: pass`, and double-counts S110 on broad handlers. BLE001/E722 are dropped where the handler
# swallows (sekure.slop.handlers reports that as swallowed-error), so one handler is never counted twice. E722 is
# tier A on semantics (a bare except also catches KeyboardInterrupt and SystemExit), not on measured precision.
RUFF_RULES: dict[str, tuple[str, str]] = {
    "S110": ("swallowed-error", "A"),
    "S112": ("swallowed-error", "A"),
    "BLE001": ("broad-catch", "B"),
    "E722": ("bare-except", "A"),
    "TRY203": ("useless-catch", "B"),
    "F401": ("unused-code", "A"),
    "F841": ("unused-code", "A"),
    "ARG": ("unused-argument", "B"),
    "F821": ("undefined-name", "A"),
    "PIE790": ("stub", "A"),
    "ERA001": ("commented-out-code", "B"),
    "T201": ("debug-output", "A"),
    "B006": ("footgun", "B"),
    "F403": ("footgun", "B"),
    "PLR0913": ("too-many-params", "B"),
    "C901": ("complexity", "B"),
}
RUFF_SELECT = tuple(RUFF_RULES)
RUFF_SIGNALS = tuple(sorted({signal for signal, _ in RUFF_RULES.values()}))

# Biome rule name -> (signal, tier). Enabled by Sekure's own config (biome.json next to this file).
BIOME_RULES: dict[str, tuple[str, str]] = {
    "noUselessCatch": ("useless-catch", "B"),
    "noEmptyBlockStatements": ("swallowed-error", "A"),  # kept only for an empty catch (see keep)
    "noUnusedVariables": ("unused-code", "A"),
    "noUnusedImports": ("unused-code", "A"),
    "noUnusedFunctionParameters": ("unused-argument", "B"),
    "noConsole": ("debug-output", "A"),
    "noExplicitAny": ("type-escape", "B"),
    "noExcessiveCognitiveComplexity": ("complexity", "B"),
    "noShadow": ("shadowing", "B"),
    "noShadowRestrictedNames": ("shadowing", "B"),
    "noVar": ("footgun", "B"),
    "noDoubleEquals": ("footgun", "B"),
}
BIOME_SIGNALS = tuple(sorted({signal for signal, _ in BIOME_RULES.values()}))
_CATCH = re.compile(r"\bcatch\b")


def ruff_signal(rule: str) -> tuple[str, str] | None:
    if rule in RUFF_RULES:
        return RUFF_RULES[rule]
    return RUFF_RULES["ARG"] if rule.startswith("ARG") and rule[3:].isdigit() else None


def biome_signal(category: str) -> tuple[str, str] | None:
    """`lint/<group>/<rule>` -> (signal, tier). Parse errors and file errors (`parse`, `fs/...`) map to None."""
    parts = category.split("/")
    return BIOME_RULES.get(parts[-1]) if len(parts) == 3 and parts[0] == "lint" else None


def biome_config_text() -> str:
    return (Path(__file__).with_name("biome.json")).read_text(encoding="utf-8")


class FileContext:
    """What `keep` needs from one file, computed once however many findings the file has."""

    def __init__(self, text: str) -> None:
        self.text = text

    @cached_property
    def lines(self) -> list[str]:
        return self.text.split("\n")  # only "\n" ends a line, as for the linters; splitlines() also splits on \f

    @cached_property
    def script(self) -> bool:
        return is_script(self.text)

    def line(self, number: int) -> str:
        return self.lines[number - 1] if 0 < number <= len(self.lines) else ""


def keep(finding: Finding, context: FileContext | str) -> bool:
    """Drop known false-positive contexts: pytest fixtures look like unused arguments; scripts and tests print;
    an empty function is often a deliberate no-op, so only an empty catch counts, and only once.
    Pass one FileContext per file: a str is re-analysed on every call."""
    if isinstance(context, str):
        context = FileContext(context)
    if finding.rule.startswith("ARG"):
        return not is_test_path(finding.path)
    if finding.rule in ("T201", "noConsole"):
        return not (is_test_path(finding.path) or context.script)
    if finding.rule == "noEmptyBlockStatements":
        return bool(_CATCH.search(context.line(finding.line)))
    if finding.rule == "noUnusedVariables":  # an unused catch binding is the empty catch counted twice
        return not _CATCH.search(context.line(finding.line))
    return True


def chunked(rels: list[str], max_files: int | None = None, max_bytes: int | None = None) -> list[list[str]]:
    max_files = max_files or MAX_CHUNK_FILES
    max_bytes = max_bytes or MAX_CHUNK_BYTES
    chunks: list[list[str]] = []
    current: list[str] = []
    size = 0
    for rel in rels:
        cost = len(rel.encode("utf-8", "surrogateescape")) + 1
        if current and (len(current) >= max_files or size + cost > max_bytes):
            chunks.append(current)
            current, size = [], 0
        current.append(rel)
        size += cost
    if current:
        chunks.append(current)
    return chunks


def _relative(filename: str, root: Path) -> str | None:
    try:
        return Path(filename).resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return None


def _parse_ruff(stdout: str, root: Path) -> list[Finding]:
    items = json.loads(stdout)
    if not isinstance(items, list):
        raise ValueError("expected a JSON list")
    found: list[Finding] = []
    for item in items:
        mapped = ruff_signal(str(item.get("code") or ""))
        rel = _relative(str(item.get("filename", "")), root)
        row = (item.get("location") or {}).get("row")
        if mapped and rel and isinstance(row, int):
            found.append(Finding(rel, row, mapped[0], mapped[1], item["code"], str(item.get("message", ""))))
    return found


def _parse_rdjson(stdout: str, root: Path) -> list[Finding]:
    """Reviewdog Diagnostic Format (Biome `--reporter=rdjson`): a fixed external format, unlike Biome's experimental
    `json` reporter. Lines are 1-based."""
    data = json.loads(stdout)
    diagnostics = data.get("diagnostics") if isinstance(data, dict) else None
    if not isinstance(diagnostics, list):
        raise ValueError("expected an rdjson object with a diagnostics list")
    found: list[Finding] = []
    for item in diagnostics:
        category = str((item.get("code") or {}).get("value", ""))
        mapped = biome_signal(category)
        location = item.get("location") or {}
        rel = _relative(str(location.get("path", "")), root)
        line = ((location.get("range") or {}).get("start") or {}).get("line")
        if mapped and rel and isinstance(line, int):
            found.append(Finding(rel, line, mapped[0], mapped[1], category.rsplit("/", 1)[-1],
                                 str(item.get("message", ""))))
    return found


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")[:200]


def _run_chunks(empty: ToolRun, base: list[str], paths: list[str], cwd: Path,
                parse: Callable[[str], list[Finding]]) -> ToolRun:
    """Run `base + chunk` per chunk of paths. Exit 0 or 1 ("findings found") is normal; anything else, a timeout or
    unreadable output means the tool's signals are not measured.
    A failing chunk is retried file by file, so one file the tool can't read leaves only that file unmeasured."""
    findings: list[Finding] = []
    unmeasured: list[str] = []
    first_error: str | None = None
    for chunk in chunked(paths):
        found, error, fatal = _invoke(empty.tool, base, chunk, cwd, parse)
        if fatal:
            return replace(empty, error=error)
        if error is None:
            findings.extend(found)
            continue
        first_error = first_error or error
        for path in chunk if len(chunk) > 1 else ():
            found, path_error, fatal = _invoke(empty.tool, base, [path], cwd, parse)
            if fatal:
                return replace(empty, error=path_error)
            if path_error is None:
                findings.extend(found)
            else:
                unmeasured.append(path)
        if len(chunk) == 1:
            unmeasured.append(chunk[0])
    if unmeasured and len(unmeasured) == len(paths):
        return replace(empty, error=first_error)
    return replace(empty, findings=tuple(findings), unmeasured_paths=tuple(unmeasured))


def _invoke(tool: str, base: list[str], chunk: list[str], cwd: Path,
            parse: Callable[[str], list[Finding]]) -> tuple[list[Finding], str | None, bool]:
    """(findings, error, fatal). Fatal (timeout, can't start) ends the whole run; a bad exit or output does not."""
    try:
        out = subprocess.run([*base, *chunk], cwd=cwd, capture_output=True, text=True,
                             timeout=TOOL_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return [], f"{tool} timed out after {TOOL_TIMEOUT_S}s", True
    except OSError as exc:
        return [], f"{tool} could not start: {exc}", True
    if out.returncode not in (0, 1):
        return [], f"{tool} exited {out.returncode}: {_first_line(out.stderr)}", False
    try:
        return parse(out.stdout), None, False
    except (ValueError, AttributeError, TypeError) as exc:
        return [], f"unreadable {tool} output: {exc}", False


def run_ruff(root: Path, rels: list[str]) -> ToolRun:
    if not rels:
        return ToolRun("ruff", RUFF_SIGNALS)
    exe = shutil.which("ruff")
    if exe is None:
        return ToolRun("ruff", RUFF_SIGNALS, error="ruff not installed (run: sekure setup)")
    # --isolated: a repo's ruff config cannot silence rules. --no-cache: never write .ruff_cache into the repo.
    base = [exe, "check", "--isolated", "--no-cache", "--config", f"lint.mccabe.max-complexity = {MAX_COMPLEXITY}",
            "--select", ",".join(RUFF_SELECT), "--output-format", "json", "--"]
    resolved = root.resolve()
    return _run_chunks(ToolRun("ruff", RUFF_SIGNALS), base, rels, root, lambda out: _parse_ruff(out, resolved))


def run_biome(root: Path, rels: list[str]) -> ToolRun:
    if not rels:
        return ToolRun("biome", BIOME_SIGNALS)
    exe = shutil.which("biome")
    if exe is None:
        return ToolRun("biome", BIOME_SIGNALS, error="biome not installed (run: sekure setup)")
    resolved = root.resolve()
    # Run from a Sekure-owned directory holding only Sekure's config, on absolute paths: verified on Biome 2.6.10
    # that neither the repo's root biome.json nor a nested `root: false` one can then change the rules.
    with tempfile.TemporaryDirectory(prefix="sekure-biome-") as config_dir:
        (Path(config_dir) / "biome.json").write_text(biome_config_text(), encoding="utf-8")
        base = [exe, "lint", f"--config-path={config_dir}", "--reporter=rdjson", "--max-diagnostics=none",
                "--colors=off", "--"]
        return _run_chunks(ToolRun("biome", BIOME_SIGNALS), base, [str(resolved / rel) for rel in rels],
                           Path(config_dir), lambda out: _parse_rdjson(out, resolved))
