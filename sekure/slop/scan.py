"""Orchestrate one slop scan: pick files, run the linters and the comment scanner, keep in-scope findings, score."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from . import diff, files, runners
from .comments import scan as scan_comments
from .model import Finding, ToolRun
from .score import Score, score

COMMENT_SIGNALS = ("chat-residue", "narrating-comment")


def scan(root: Path, targets: list[str], base: str | None = None) -> Score:
    """Score the files under `targets` (default: the whole root). With `base`, only lines changed since it count."""
    root = root.resolve()
    changed = diff.changed_lines(root, base) if base is not None else None
    rels = files.discover(root, targets)
    if changed is not None:
        rels = [rel for rel in rels if rel in changed and changed[rel] != set()]
    sources = {src.path: src for rel in rels if (src := files.load(root, rel)) is not None}
    lexed = {path: files.lex(src.text, src.lang) for path, src in sources.items()}

    def in_scope(path: str, line: int) -> bool:
        lines = None if changed is None else changed.get(path)
        return lines is None or line in lines

    def kept(run: ToolRun) -> ToolRun:
        findings = tuple(f for f in run.findings
                         if f.path in sources and in_scope(f.path, f.line) and runners.keep(f, sources[f.path].text))
        return replace(run, findings=findings)

    comment_findings: list[Finding] = []
    for path, src in sources.items():
        comment_findings.extend(scan_comments(src, lexed[path]))
    runs = [kept(ToolRun("comments", COMMENT_SIGNALS, tuple(comment_findings)))]
    python = [path for path, src in sources.items() if src.lang == "python"]
    if python:
        runs.append(kept(runners.run_ruff(root, python)))
    scripts = [path for path, src in sources.items() if src.lang == "js"]
    if scripts:
        runs.append(kept(runners.run_biome(root, scripts)))
    logical = sum(1 for path, lex in lexed.items() for line in lex.code_lines if in_scope(path, line))
    return score(runs, logical, len(sources))
