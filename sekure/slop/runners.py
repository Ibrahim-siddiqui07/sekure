"""External linters run by subprocess: argv lists only (no shell), `--` before paths, a timeout, chunked paths."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .files import is_script, is_test_path
from .model import Finding, ToolRun

TOOL_TIMEOUT_S = 60
MAX_CHUNK_FILES = 500
MAX_CHUNK_BYTES = 100_000  # far under ARG_MAX on macOS (1 MiB) and Linux
MAX_COMPLEXITY = 15  # cyclomatic (C901); ruff has no cognitive-complexity rule

# rule (or rule prefix) -> (signal, tier). SIM105 is left out: it suggests a rewrite, fires on narrow intentional
# `except KeyError: pass`, and double-counts S110 on broad handlers.
RUFF_RULES: dict[str, tuple[str, str]] = {
    "BLE001": ("error-handling", "A"),
    "S110": ("error-handling", "A"),
    "E722": ("error-handling", "A"),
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


def ruff_signal(rule: str) -> tuple[str, str] | None:
    if rule in RUFF_RULES:
        return RUFF_RULES[rule]
    return RUFF_RULES["ARG"] if rule.startswith("ARG") and rule[3:].isdigit() else None


def keep(finding: Finding, text: str) -> bool:
    """Drop known false-positive contexts: pytest fixtures look like unused arguments; scripts and tests print."""
    if finding.rule.startswith("ARG"):
        return not is_test_path(finding.path)
    if finding.rule == "T201":
        return not (is_test_path(finding.path) or is_script(text))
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


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")[:200]


def run_ruff(root: Path, rels: list[str]) -> ToolRun:
    if not rels:
        return ToolRun("ruff", RUFF_SIGNALS)
    exe = shutil.which("ruff")
    if exe is None:
        return ToolRun("ruff", RUFF_SIGNALS, error="ruff not installed (run: sekure setup)")
    base = [exe, "check", "--isolated", "--no-cache", "--config", f"lint.mccabe.max-complexity = {MAX_COMPLEXITY}",
            "--select", ",".join(RUFF_SELECT), "--output-format", "json", "--"]
    resolved = root.resolve()
    findings: list[Finding] = []
    for chunk in chunked(rels):
        try:
            out = subprocess.run([*base, *chunk], cwd=root, capture_output=True, text=True,
                                 timeout=TOOL_TIMEOUT_S, check=False)
        except subprocess.TimeoutExpired:
            return ToolRun("ruff", RUFF_SIGNALS, error=f"ruff timed out after {TOOL_TIMEOUT_S}s")
        except OSError as exc:
            return ToolRun("ruff", RUFF_SIGNALS, error=f"ruff could not start: {exc}")
        if out.returncode not in (0, 1):  # 1 means "findings found"; anything else is a failure
            return ToolRun("ruff", RUFF_SIGNALS, error=f"ruff exited {out.returncode}: {_first_line(out.stderr)}")
        try:
            findings.extend(_parse_ruff(out.stdout, resolved))
        except (ValueError, AttributeError, TypeError) as exc:
            return ToolRun("ruff", RUFF_SIGNALS, error=f"unreadable ruff output: {exc}")
    return ToolRun("ruff", RUFF_SIGNALS, tuple(findings))
