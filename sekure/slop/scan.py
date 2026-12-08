"""Orchestrate slop scans: pick files, run the linters, the comment scanner and the duplication pass, keep in-scope
findings, then score them (`scan`) or compare each changed file with its base version (`ratchet`)."""
from __future__ import annotations

import re
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from . import diff, dupes, files, handlers, runners
from .comments import scan as scan_comments
from .files import Lexed, Source
from .model import Finding, ToolRun
from .score import Lang, Score, dedupe, score

COMMENT_SIGNALS = ("chat-residue", "narrating-comment", "unexplained-suppression", "file-suppression", "todo-marker")
DUPLICATION_SIGNALS = ("duplicated-block",)
HANDLER_SIGNALS = ("swallowed-error",)
BROAD_RULES = frozenset({"BLE001", "E722"})  # dropped on a handler that swallows: reported once, as swallowed-error
HANDLER_NOQA = frozenset({"BLE001", "E722", "S110", "S112"})
_NOQA = re.compile(r"(?:^|#)\s*noqa\b(?::\s*(?P<codes>[A-Z]+[0-9]+(?:\s*,\s*[A-Z]+[0-9]+)*))?", re.IGNORECASE)
Scope = Callable[[str, int], bool]
STRUCTURAL = {"python": "ruff", "js": "biome"}  # the linter that must run for a language to be graded


def _everywhere(_path: str, _line: int) -> bool:
    return True


def _load(root: Path, rels: list[str]) -> dict[str, Source]:
    return {src.path: src for rel in rels if (src := files.load(root, rel)) is not None}


def _duplication(corpus: dict[str, Source], lexed: dict[str, Lexed], sources: dict[str, Source],
                 in_scope: Scope) -> ToolRun:
    try:
        blocks = dupes.find(corpus.values(), lexed)
    except dupes.TooLarge as exc:
        return ToolRun("duplication", DUPLICATION_SIGNALS, error=str(exc))
    found: list[Finding] = []
    for block in blocks:
        line = next((n for n in range(block.start, block.end + 1) if in_scope(block.path, n)), None)
        if block.path in sources and line is not None:
            found.append(Finding(block.path, line, "duplicated-block", "B", "sekure.duplicated-block",
                                 f"{block.lines} duplicated lines ({block.start}-{block.end}); "
                                 f"another copy at {block.other[0]}:{block.other[1]}"))
    return ToolRun("duplication", DUPLICATION_SIGNALS, tuple(found))


def _noqa(lexed: Lexed, line: int) -> bool:
    """The line's comment silences one of the exception rules (or everything, with a bare `noqa`)."""
    for comment in lexed.comments:
        found = _NOQA.search(comment.text[:300]) if comment.line == line else None
        if found and (found.group("codes") is None
                      or HANDLER_NOQA & {c.strip().upper() for c in found.group("codes").split(",")}):
            return True
    return False


def _handlers(sources: dict[str, Source], lexed: dict[str, Lexed]) -> tuple[ToolRun, dict[str, set[int]]]:
    """Swallowed errors (tier A), and the Python handler lines where a broad-catch finding would double-count."""
    found: list[Finding] = []
    swallowing: dict[str, set[int]] = {}
    for path, src in sources.items():
        if src.lang == "python":
            for handler in handlers.python_handlers(src.text):
                if handler.broad and handler.swallows:
                    swallowing.setdefault(path, set()).add(handler.line)
                    if not _noqa(lexed[path], handler.line):
                        found.append(Finding(path, handler.line, "swallowed-error", "A", "sekure.swallowed-error",
                                             "broad handler swallows the error: it only passes, continues or "
                                             "returns nothing"))
        else:
            found.extend(Finding(path, line, "swallowed-error", "A", "sekure.swallowed-error",
                                 "catch swallows the error: empty, or it only calls console.*")
                         for line in handlers.js_swallowing(lexed[path]))
    return ToolRun("handlers", HANDLER_SIGNALS, tuple(found)), swallowing


def _runs(root: Path, sources: dict[str, Source], corpus: dict[str, Source],
          in_scope: Scope = _everywhere) -> tuple[list[ToolRun], dict[str, Lexed]]:
    """Every tool's findings on `sources` that are in scope and not a known false positive. `corpus` (a superset of
    `sources`) is what duplicated blocks are matched against."""
    lexed = {path: files.lex(src.text, src.lang) for path, src in {**corpus, **sources}.items()}
    contexts = {path: runners.FileContext(src.text) for path, src in sources.items()}

    def kept(run: ToolRun) -> ToolRun:
        return replace(run, findings=tuple(
            f for f in run.findings
            if f.path in sources and in_scope(f.path, f.line) and runners.keep(f, contexts[f.path])))

    comment_findings = [f for path, src in sources.items() for f in scan_comments(src, lexed[path])]
    handler_run, swallowing = _handlers(sources, lexed)
    runs = [kept(ToolRun("comments", COMMENT_SIGNALS, tuple(comment_findings))), kept(handler_run)]
    python = [path for path, src in sources.items() if src.lang == "python"]
    if python:
        ruff = kept(runners.run_ruff(root, python))
        runs.append(replace(ruff, findings=tuple(
            f for f in ruff.findings if not (f.rule in BROAD_RULES and f.line in swallowing.get(f.path, ())))))
    scripts = [path for path, src in sources.items() if src.lang == "js"]
    if scripts:
        runs.append(kept(runners.run_biome(root, scripts)))
    runs.append(_duplication({**corpus, **sources}, lexed, sources, in_scope))
    return runs, lexed


def _unmeasured(sources: dict[str, Source], runs: list[ToolRun]) -> dict[str, str]:
    """Languages among `sources` whose structural linter did not run, with the reason."""
    tools = {run.tool: run for run in runs}
    found: dict[str, str] = {}
    for lang, tool in STRUCTURAL.items():
        if any(src.lang == lang for src in sources.values()):
            run = tools.get(tool)
            if run is None or not run.measured:
                found[lang] = (run.error if run else None) or f"{tool} did not run"
    return found


def _unchecked(runs: list[ToolRun], paths: set[str]) -> dict[str, str]:
    """Files among `paths` that a linter ran on but could not check: a gate must not pass them."""
    return {path: f"{run.tool} could not check {path}"
            for run in runs if run.measured for path in sorted(run.unmeasured_paths) if path in paths}


def scan(root: Path, targets: list[str], base: str | None = None) -> Score:
    """Score the files under `targets` (default: the whole root). With `base`, only lines changed since it count."""
    started = time.monotonic()
    root = root.resolve()
    changed = diff.changed_lines(root, base) if base is not None else None
    every = files.discover(root, [])
    rels = files.discover(root, targets) if targets else every
    if changed is not None:
        rels = [rel for rel in rels if rel in changed and changed[rel] != set()]
    sources = _load(root, rels)
    corpus = sources if rels is every else {**_load(root, every), **sources}

    def in_scope(path: str, line: int) -> bool:
        lines = None if changed is None else changed.get(path)
        return lines is None or line in lines

    runs, lexed = _runs(root, sources, corpus, in_scope)
    lines = {path: sum(1 for line in lexed[path].code_lines if in_scope(path, line)) for path in sources}
    unmeasured = _unmeasured(sources, runs)
    languages: dict[str, Lang] = {}
    for lang in STRUCTURAL:
        paths = [path for path, src in sources.items() if src.lang == lang]
        if paths:
            languages[lang] = Lang(sum(lines[p] for p in paths), len(paths), lang not in unmeasured,
                                   unmeasured.get(lang, ""))
    result = score(runs, sum(lines.values()), len(sources), languages, lambda path: sources[path].lang)
    result.unchecked = _unchecked(runs, set(sources))
    result.elapsed_s = round(time.monotonic() - started, 2)
    return result


@dataclass(frozen=True)
class Worse:
    path: str
    signal: str
    was: int
    now: int


@dataclass
class Ratchet:
    files: list[str]
    worse: list[Worse] = field(default_factory=list)
    not_measured: dict[str, str] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)  # changed files not compared: path -> why
    unmeasured: dict[str, str] = field(default_factory=dict)  # changed language -> why its linter did not run


def _counts(runs: list[ToolRun]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for finding in dedupe([f for run in runs if run.measured for f in run.findings]):
        key = (finding.path, finding.signal)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _base_sources(root: Path, sha: str, paths: list[str], old_paths: dict[str, str | None],
                  scratch: Path) -> tuple[dict[str, Source], dict[str, str | None]]:
    """Each changed file's text at `sha`, written under the file's current name into `scratch` (never the repo).
    Returns the base sources, and for files that exist at base but can't be compared, why (None: unreadable)."""
    before: dict[str, Source] = {}
    incomparable: dict[str, str | None] = {}
    for path in paths:
        old = old_paths.get(path)
        text = diff.show(root, sha, old) if old else None
        if text is None:
            continue  # new since base: compared with zero
        target = scratch / path
        if scratch not in target.resolve().parents:
            incomparable[path] = None
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        src, reason = files.inspect(scratch, path)
        if src is None:
            incomparable[path] = reason
        else:
            before[path] = src
    return before, incomparable


def _line_key(src: Source, finding: Finding) -> tuple[str, str, str]:
    lines = src.text.split("\n")
    text = lines[finding.line - 1] if 0 < finding.line <= len(lines) else ""
    return src.lang, finding.signal, " ".join(text.split())


def _carried(runs_before: list[ToolRun], gone: dict[str, Source], runs_now: list[ToolRun],
             new: dict[str, Source]) -> dict[tuple[str, str], int]:
    """A rename git can't pair (heavy edits) is a delete plus an add. A new file's finding is carried over, not
    blamed, only when a deleted file had the same finding on the same (whitespace-normalized) line at base; each
    base finding is carried once. Unrelated files never offset each other."""
    credit = Counter(_line_key(gone[f.path], f) for f in dedupe([f for run in runs_before if run.measured
                                                                 for f in run.findings]) if f.path in gone)
    carried: dict[tuple[str, str], int] = {}
    for finding in dedupe([f for run in runs_now if run.measured for f in run.findings]):
        if finding.path in new and credit[key := _line_key(new[finding.path], finding)] > 0:
            credit[key] -= 1
            carried[(finding.path, finding.signal)] = carried.get((finding.path, finding.signal), 0) + 1
    return carried


def _in_targets(path: str, targets: list[str], root: Path) -> bool:
    """A deleted path (no longer on disk) is under one of the targets; no targets means the whole root."""
    if not targets:
        return files.language(path) is not None and not files.excluded(path)
    rels = [files.target_rel(root, t) or "." for t in targets]
    return files.language(path) is not None and not files.excluded(path) and any(
        rel == "." or path == rel or path.startswith(rel.rstrip("/") + "/") for rel in rels)


def ratchet(root: Path, targets: list[str], base: str) -> Ratchet:
    """Fail-only-if-worse: each changed file's per-signal finding counts now versus at `base`. Legacy slop a change
    didn't add is never blamed; a new file is compared with zero."""
    root = root.resolve()
    sha = diff.resolve_base(root, base)
    old_paths, deleted, filtered = diff.changes(root, sha)
    allowed = set(files.discover(root, targets))
    changed = sorted(path for path in old_paths if path in allowed)
    inspected = {path: files.inspect(root, path) for path in changed}
    now = {path: src for path, (src, _) in inspected.items() if src is not None}
    skipped = {path: reason for path, (src, reason) in inspected.items() if src is None and reason}
    skipped.update({path: "filtered" for path in filtered if path in allowed})
    corpus_now = {**_load(root, files.discover(root, [])), **now}
    with tempfile.TemporaryDirectory(prefix="sekure-ratchet-") as scratch_dir:
        scratch = Path(scratch_dir).resolve()
        before, incomparable = _base_sources(root, sha, changed, old_paths, scratch)
        gone, _ = _base_sources(root, sha, [p for p in deleted if _in_targets(p, targets, root)],
                                {p: p for p in deleted}, scratch)
        corpus_before = {**{p: s for p, s in corpus_now.items() if p not in now}, **before}
        runs_now, _ = _runs(root, now, corpus_now)
        runs_before, _ = _runs(scratch, {**before, **gone}, corpus_before)
    broken_before = {s for run in runs_before if not run.measured for s in run.signals}
    # A file a tool could not check (on either side) is not compared for that tool's signals; other files still are.
    unchecked = {(path, s) for run in runs_before + runs_now for path in run.unmeasured_paths for s in run.signals}
    measured = sorted({s for run in runs_now if run.measured for s in run.signals} - broken_before)
    was, is_now = _counts(runs_before), _counts(runs_now)
    compared = sorted(set(now) - set(incomparable))
    carried = _carried(runs_before, gone, runs_now, {p: s for p, s in now.items() if old_paths.get(p) is None})
    worse = []
    for path in compared:
        for signal in measured:
            if (path, signal) in unchecked:
                continue
            then = was.get((path, signal), 0) + carried.get((path, signal), 0)
            count = is_now.get((path, signal), 0)
            if count > then:
                worse.append(Worse(path, signal, then, count))
    # A file that was ordinary at base and now carries a generated marker hides everything in it: worse.
    worse.extend(Worse(path, "became-generated", 0, 1) for path, reason in skipped.items()
                 if reason == "generated" and path in before)
    skipped.update({path: f"{reason} at base" for path, reason in incomparable.items() if reason and path in now})
    not_measured = {run.tool: run.error for run in sorted(runs_now + runs_before, key=lambda r: r.tool)
                    if run.error is not None}
    for run in runs_now:
        not_measured.update(run.partial_note())
    unmeasured = _unmeasured(now, runs_now)
    unmeasured.update(_unchecked(runs_now, set(now)))
    return Ratchet(compared, sorted(worse, key=lambda w: (w.path, w.signal)), not_measured,
                   dict(sorted(skipped.items())), unmeasured)
