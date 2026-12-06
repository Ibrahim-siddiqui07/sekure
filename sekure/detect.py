"""Best-effort detection used to pre-fill the onboarding interview."""
from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass
from pathlib import Path

from .profile import DEFAULT_CRITICAL_PATHS

JS_FRAMEWORKS = ("next", "react", "vue", "svelte", "@sveltejs/kit", "express", "fastify", "@nestjs/core", "hono")
UI_FRAMEWORKS = {"next", "react", "vue", "svelte", "@sveltejs/kit"}
JS_TESTS = {"vitest": "vitest", "jest": "jest", "@playwright/test": "playwright", "cypress": "cypress"}
PY_FRAMEWORKS = ("fastapi", "django", "flask", "starlette")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", ".next", "__pycache__", ".sekure"}
CRITICAL_WORDS = {"payout", "payouts", "wallet", "ledger", "token", "tokens", "oauth", "sso", "kyc", "admin"}
MAX_DEPTH = 4


@dataclass(frozen=True)
class Stack:
    languages: tuple[str, ...]
    frameworks: tuple[str, ...]
    test: tuple[str, ...]
    has_ui: bool


def _package_deps(root: Path) -> dict[str, str] | None:
    pkg = root / "package.json"
    if not pkg.is_file():
        return None
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return {**data.get("dependencies", {}), **data.get("devDependencies", {})}


def _python_text(root: Path) -> str | None:
    texts = [(root / f).read_text(encoding="utf-8") for f in ("pyproject.toml", "requirements.txt", "setup.py") if (root / f).is_file()]
    return "\n".join(texts).lower() if texts else None


def detect_stack(root: Path) -> Stack:
    languages: list[str] = []
    frameworks: list[str] = []
    tests: list[str] = []
    deps = _package_deps(root)
    if deps is not None:
        languages.append("typescript" if "typescript" in deps or (root / "tsconfig.json").is_file() else "javascript")
        frameworks += [f for f in JS_FRAMEWORKS if f in deps]
        tests += [name for dep, name in JS_TESTS.items() if dep in deps]
    py = _python_text(root)
    if py is not None:
        languages.append("python")
        frameworks += [f for f in PY_FRAMEWORKS if f in py]
        if "pytest" in py:
            tests.append("pytest")
    for marker, language in (("go.mod", "go"), ("Cargo.toml", "rust")):
        if (root / marker).is_file():
            languages.append(language)
    return Stack(tuple(languages), tuple(frameworks), tuple(tests), any(f in UI_FRAMEWORKS for f in frameworks))


def detect_critical_paths(root: Path) -> tuple[str, ...]:
    found: list[str] = []
    for directory in _walk_dirs(root, 0):
        rel = directory.relative_to(root).as_posix()
        if directory.name.lower() in CRITICAL_WORDS and not _covered(rel):
            found.append(f"{rel}/**")
    return tuple(sorted(found))


def _covered(rel: str) -> bool:
    probe = f"{rel}/x"
    return any(fnmatch.fnmatch(probe, glob) or fnmatch.fnmatch(rel, glob) for glob in DEFAULT_CRITICAL_PATHS)


def _walk_dirs(directory: Path, depth: int):
    if depth > MAX_DEPTH:
        return
    try:
        children = sorted(p for p in directory.iterdir() if p.is_dir() and not p.is_symlink() and p.name not in SKIP_DIRS)
    except OSError:
        return
    for child in children:
        yield child
        yield from _walk_dirs(child, depth + 1)
