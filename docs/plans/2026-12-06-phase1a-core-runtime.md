# Sekure Phase 1a: Core Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the stdlib-only Python runtime behind Sekure: profiles and presets, skill catalog, prompt matcher, session context, token budget, doctor, project detection, onboarding writer, status line, the two Phase 1 hooks, and the `sekure` CLI.

**Architecture:** A pure-function core lives in the `sekure/` package (no I/O in most modules), so it is easy to test. Thin I/O layers (`hook_entry.py`, `cli.py`) wrap it. Hooks import the package directly from the plugin directory, so they never depend on the CLI being installed. All config is TOML (`tomllib`). Writes are atomic and diff-first.

**Tech Stack:** Python ≥3.11 stdlib only (runtime). pytest + pytest-cov (dev, via `uv run --with`).

**Spec:** `docs/specs/2026-12-06-sekure-design.md` (sections 6.5–6.11).

**Test command used throughout:** `uv run --no-project --with pytest --with pytest-cov python -m pytest`. Shown below as `PYTEST`.

---

## File map

| File | Responsibility |
|---|---|
| `pyproject.toml` | packaging, console script, pytest config |
| `sekure/__init__.py` | `__version__` |
| `sekure/paths.py` | every filesystem location (env-overridable) |
| `sekure/tomlw.py` | minimal TOML writer (stdlib only reads TOML) |
| `sekure/profile.py` | presets, `extends`, overrides, invariants → `Profile` |
| `sekure/presets/*.toml` | six built-in presets |
| `sekure/skills.py` | SKILL.md frontmatter parsing → `Skill` catalog |
| `sekure/matcher.py` | prompt → likely skill (keyword, no LLM) |
| `sekure/state.py` | `.sekure/state.json` (off switch, current step) |
| `sekure/deps.toml` | external tools: check/install argv, license |
| `sekure/doctor.py` | probe tools in parallel, read/write cache |
| `sekure/context.py` | render the SessionStart context block |
| `sekure/budget.py` | always-on token budget measurement |
| `sekure/detect.py` | stack + critical-path detection |
| `sekure/onboard.py` | plan/diff/apply project files from interview answers |
| `sekure/statusline.py` | status line rendering |
| `sekure/hook_entry.py` | hook stdin/stdout handling, never crashes |
| `sekure/installer.py` | `setup`: install plan + statusLine settings merge |
| `sekure/cli.py` | argparse front-end |
| `hooks/hooks.json`, `hooks/session_start.py`, `hooks/prompt_hint.py` | plugin hook wiring |
| `tests/…` | one test module per source module + hook contract tests |

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `sekure/__init__.py`, `tests/__init__.py`, `tests/test_version.py`, `LICENSE`

- [ ] **Step 1: Write the failing test**

`tests/test_version.py`:
```python
import tomllib
from pathlib import Path

import sekure


def test_version_matches_pyproject():
    data = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    assert sekure.__version__ == data["project"]["version"]
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_version.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'sekure'` or missing pyproject).

- [ ] **Step 3: Implement**

`pyproject.toml`:
```toml
[build-system]
requires = ["setuptools>=69"]
build-backend = "setuptools.build_meta"

[project]
name = "sekure"
version = "0.1.0"
description = "Agent harness: clean, secure, low-slop code, shipped fast and cheap."
readme = "README.md"
requires-python = ">=3.11"
license = "MIT"
dependencies = []

[project.scripts]
sekure = "sekure.cli:main"

[tool.setuptools.packages.find]
include = ["sekure*"]

[tool.setuptools.package-data]
sekure = ["presets/*.toml", "deps.toml", "templates/*.md"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
pythonpath = ["."]
```

`sekure/__init__.py`:
```python
__version__ = "0.1.0"
```

`tests/__init__.py`: empty file.

`LICENSE`: the standard MIT license text, `Copyright (c) 2026 Sekure contributors`.

`README.md`: one line for now: `# Sekure\n\nAgent harness. Docs land in Phase 1b.\n`

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_version.py`
Expected: `1 passed`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml sekure/__init__.py tests/ LICENSE README.md
git commit -m "chore: scaffold sekure python package"
```

---

### Task 2: Paths

**Files:**
- Create: `sekure/paths.py`, `tests/test_paths.py`

- [ ] **Step 1: Write the failing test**

`tests/test_paths.py`:
```python
from pathlib import Path

from sekure import paths


def test_sekure_home_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    assert paths.sekure_home() == tmp_path


def test_skills_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(tmp_path))
    assert paths.skills_dir() == tmp_path


def test_skills_dir_default_is_plugin_root():
    assert paths.skills_dir() == paths.plugin_root() / "skills"


def test_project_files(tmp_path):
    assert paths.profile_path(tmp_path) == tmp_path / ".sekure" / "profile.toml"
    assert paths.state_path(tmp_path) == tmp_path / ".sekure" / "state.json"


def test_find_project_root_prefers_sekure_dir(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pkg" / ".sekure").mkdir(parents=True)
    deep = tmp_path / "pkg" / "src" / "x"
    deep.mkdir(parents=True)
    assert paths.find_project_root(deep) == tmp_path / "pkg"


def test_find_project_root_falls_back_to_git(tmp_path):
    (tmp_path / ".git").mkdir()
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    assert paths.find_project_root(deep) == tmp_path


def test_find_project_root_falls_back_to_start(tmp_path):
    assert paths.find_project_root(tmp_path) == tmp_path
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_paths.py`
Expected: FAIL (`ImportError: cannot import name 'paths'`).

- [ ] **Step 3: Implement**

`sekure/paths.py`:
```python
from __future__ import annotations

import os
from pathlib import Path

PROJECT_DIR = ".sekure"


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def plugin_root() -> Path:
    return package_dir().parent


def sekure_home() -> Path:
    return Path(os.environ.get("SEKURE_HOME") or Path.home() / ".sekure")


def skills_dir() -> Path:
    return Path(os.environ.get("SEKURE_SKILLS_DIR") or plugin_root() / "skills")


def agents_dir() -> Path:
    return plugin_root() / "agents"


def doctor_cache_path() -> Path:
    return sekure_home() / "doctor.json"


def log_path() -> Path:
    return sekure_home() / "logs" / "hooks.log"


def profile_path(root: Path) -> Path:
    return root / PROJECT_DIR / "profile.toml"


def state_path(root: Path) -> Path:
    return root / PROJECT_DIR / "state.json"


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    candidates = [start, *start.parents]
    for directory in candidates:
        if (directory / PROJECT_DIR).is_dir():
            return directory
    for directory in candidates:
        if (directory / ".git").exists():
            return directory
    return start
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_paths.py`
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/paths.py tests/test_paths.py
git commit -m "feat: add path resolution with env overrides"
```

---

### Task 3: Minimal TOML writer

**Files:**
- Create: `sekure/tomlw.py`, `tests/test_tomlw.py`

- [ ] **Step 1: Write the failing test**

`tests/test_tomlw.py`:
```python
import tomllib

import pytest

from sekure.tomlw import dumps


def test_roundtrip_nested_tables():
    data = {
        "sekure_version": "0.1.0",
        "team": False,
        "priorities": ["security", "speed"],
        "stack": {"languages": ["python"], "frameworks": []},
        "overrides": {"review.sample_rate": 1.0, "panel.auto": "off"},
        "deep": {"a": {"b": 3}},
    }
    assert tomllib.loads(dumps(data)) == data


def test_escapes_strings():
    data = {"s": 'quote " backslash \\ newline \n unicode é'}
    assert tomllib.loads(dumps(data)) == data


def test_rejects_unsupported_types():
    with pytest.raises(TypeError):
        dumps({"x": object()})
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_tomlw.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'sekure.tomlw'`).

- [ ] **Step 3: Implement**

`sekure/tomlw.py`:
```python
"""Minimal TOML writer for Sekure's own config shapes (stdlib only reads TOML)."""
from __future__ import annotations

import json
import re
from typing import Any

_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def dumps(data: dict[str, Any]) -> str:
    lines: list[str] = []
    _emit_table(data, [], lines)
    return "\n".join(lines).strip() + "\n"


def _key(key: str) -> str:
    return key if _BARE_KEY.match(key) else json.dumps(key, ensure_ascii=False)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    raise TypeError(f"unsupported TOML value type: {type(value).__name__}")


def _emit_table(table: dict[str, Any], path: list[str], lines: list[str]) -> None:
    scalars = {k: v for k, v in table.items() if not isinstance(v, dict)}
    subtables = {k: v for k, v in table.items() if isinstance(v, dict)}
    if path and (scalars or not subtables):
        lines.extend(["", "[" + ".".join(_key(p) for p in path) + "]"])
    for key, value in scalars.items():
        lines.append(f"{_key(key)} = {_value(value)}")
    for key, value in subtables.items():
        _emit_table(value, [*path, key], lines)
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_tomlw.py`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/tomlw.py tests/test_tomlw.py
git commit -m "feat: add minimal TOML writer"
```

---

### Task 4: Presets and profile resolution

**Files:**
- Create: `sekure/presets/balanced.toml`, `ship-fast.toml`, `fortress.toml`, `perf-first.toml`, `prototype.toml`, `regulated.toml`
- Create: `sekure/profile.py`, `tests/test_profile.py`

- [ ] **Step 1: Write the presets**

`sekure/presets/balanced.toml`:
```toml
description = "Default. Safe and steady: full rigor on critical paths, sampled review elsewhere."

[review]
sample_rate = 0.5
model = "sonnet"

[security]
scope = "critical"

[panel]
auto = "high-stakes"

[slop]
warn_grade = "C"

[hooks]
block_tier = true
warn_tier = true

[matcher]
enabled = true

[perf]
fast_anything = false

[audit]
log = false

[critical]
model = "opus"

[skills]
disabled = []
```

`sekure/presets/ship-fast.toml`:
```toml
description = "Speed first. Rigor only where it is critical."
extends = "balanced"

[review]
sample_rate = 0.2

[panel]
auto = "critical-only"

[slop]
warn_grade = "D"
```

`sekure/presets/fortress.toml`:
```toml
description = "Safety first. Everything reviewed on the strongest model."
extends = "balanced"

[review]
sample_rate = 1.0
model = "opus"

[security]
scope = "all"

[panel]
auto = "every-plan"

[slop]
warn_grade = "B"
```

`sekure/presets/perf-first.toml`:
```toml
description = "Performance first. Measure, optimize natively, Rust ports allowed after review."
extends = "balanced"

[perf]
fast_anything = true
```

`sekure/presets/prototype.toml`:
```toml
description = "Throwaway or hackathon work. Warnings off; hard blocks stay on."
extends = "ship-fast"

[review]
sample_rate = 0.0

[slop]
warn_grade = "E"

[hooks]
warn_tier = false
```

`sekure/presets/regulated.toml`:
```toml
description = "Fintech, health, or compliance-bound work. Fortress plus an audit trail."
extends = "fortress"

[audit]
log = true
```

- [ ] **Step 2: Write the failing test**

`tests/test_profile.py`:
```python
from pathlib import Path

import pytest

from sekure import profile as prof
from sekure.tomlw import dumps

BUILTIN = [Path(prof.__file__).parent / "presets"]


def write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(data))
    return path


def test_all_builtin_presets_resolve():
    for name in ("balanced", "ship-fast", "fortress", "perf-first", "prototype", "regulated"):
        cfg = prof.resolve_preset(name, BUILTIN)
        assert cfg["critical"]["model"] == "opus"
        assert "description" not in cfg and "extends" not in cfg


def test_extends_chain_merges_parent_first():
    cfg = prof.resolve_preset("prototype", BUILTIN)
    assert cfg["panel"]["auto"] == "critical-only"  # from ship-fast
    assert cfg["review"]["sample_rate"] == 0.0  # own value wins
    assert cfg["review"]["model"] == "sonnet"  # from balanced


def test_user_preset_dir_takes_precedence(tmp_path):
    write(tmp_path / "mine.toml", {"extends": "fortress", "slop": {"warn_grade": "A"}})
    cfg = prof.resolve_preset("mine", [tmp_path, *BUILTIN])
    assert cfg["slop"]["warn_grade"] == "A"
    assert cfg["security"]["scope"] == "all"


def test_unknown_preset_raises():
    with pytest.raises(prof.ProfileError, match="unknown preset"):
        prof.resolve_preset("nope", BUILTIN)


def test_cycle_raises(tmp_path):
    write(tmp_path / "a.toml", {"extends": "b"})
    write(tmp_path / "b.toml", {"extends": "a"})
    with pytest.raises(prof.ProfileError, match="cycle"):
        prof.resolve_preset("a", [tmp_path])


def test_invalid_toml_raises(tmp_path):
    (tmp_path / "bad.toml").write_text("x = [")
    with pytest.raises(prof.ProfileError, match="invalid TOML"):
        prof.resolve_preset("bad", [tmp_path])


def test_overrides_apply_and_invariants_hold():
    p = prof.build_profile(
        {
            "preset": "balanced",
            "overrides": {"review.sample_rate": 1.0, "critical.model": "haiku", "hooks.block_tier": False},
        },
        BUILTIN,
    )
    assert p.config["review"]["sample_rate"] == 1.0
    assert p.config["critical"]["model"] == "opus"
    assert p.config["hooks"]["block_tier"] is True
    assert len(p.violations) == 2


def test_unknown_override_section_raises():
    with pytest.raises(prof.ProfileError, match="unknown sections"):
        prof.build_profile({"overrides": {"nonsense.x": 1}}, BUILTIN)


def test_unknown_priority_raises():
    with pytest.raises(prof.ProfileError, match="unknown priorities"):
        prof.build_profile({"priorities": ["vibes"]}, BUILTIN)


def test_default_critical_paths_cannot_be_removed():
    p = prof.build_profile({"critical_paths": ["src/billing/**"]}, BUILTIN)
    assert "src/billing/**" in p.critical_paths
    assert set(prof.DEFAULT_CRITICAL_PATHS) <= set(p.critical_paths)


def test_build_profile_does_not_mutate_input():
    raw = {"overrides": {"review.sample_rate": 1.0}}
    prof.build_profile(raw, BUILTIN)
    assert raw == {"overrides": {"review.sample_rate": 1.0}}


def test_load_profile_missing_returns_none(tmp_path):
    assert prof.load_profile(tmp_path, BUILTIN) is None


def test_load_profile_reads_file(tmp_path):
    write(tmp_path / ".sekure" / "profile.toml", {"sekure_version": "0.1.0", "preset": "fortress"})
    p = prof.load_profile(tmp_path, BUILTIN)
    assert p.preset == "fortress" and p.sekure_version == "0.1.0"
```

- [ ] **Step 3: Run it and confirm it fails**

Run: `PYTEST tests/test_profile.py`
Expected: FAIL (`ImportError: cannot import name 'profile'`).

- [ ] **Step 4: Implement**

`sekure/profile.py`:
```python
"""Profile resolution: preset chain -> overrides -> invariants."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths

PRIORITIES = ("security", "speed", "performance", "readability", "cost")
DEFAULT_PRESET = "balanced"
DEFAULT_CRITICAL_PATHS = (
    "**/auth/**",
    "**/session*/**",
    "**/payment*/**",
    "**/billing/**",
    "**/checkout/**",
    "**/crypto/**",
    "**/secrets/**",
    "**/permissions/**",
    "**/rbac/**",
    "**/migrations/**",
    "infra/**",
    "terraform/**",
    ".github/workflows/**",
    ".claude/**",
    ".mcp.json",
)
INVARIANTS: dict[str, Any] = {"critical.model": "opus", "hooks.block_tier": True}
_PRESET_META_KEYS = ("extends", "description")


class ProfileError(ValueError):
    """Raised for any invalid preset or profile content."""


@dataclass(frozen=True)
class Profile:
    sekure_version: str
    preset: str
    priorities: tuple[str, ...]
    critical_paths: tuple[str, ...]
    team: bool
    stack: dict[str, Any]
    features: dict[str, Any]
    config: dict[str, Any]
    violations: tuple[str, ...] = ()

    def disabled_skills(self) -> frozenset[str]:
        disabled = set(self.config.get("skills", {}).get("disabled", []))
        if self.features.get("browser") is False:
            disabled.add("browser")
        if self.features.get("vault") is False:
            disabled.add("vault")
        return frozenset(disabled)


def preset_dirs() -> list[Path]:
    return [paths.sekure_home() / "presets", paths.package_dir() / "presets"]


def read_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"{path}: invalid TOML: {exc}") from exc


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def unflatten(flat: dict[str, Any]) -> dict[str, Any]:
    nested: dict[str, Any] = {}
    for dotted, value in flat.items():
        nested = deep_merge(nested, _nest(dotted.split("."), value))
    return nested


def _nest(parts: list[str], value: Any) -> dict[str, Any]:
    return {parts[0]: value} if len(parts) == 1 else {parts[0]: _nest(parts[1:], value)}


def _get(cfg: dict[str, Any], dotted: str) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _find_preset(name: str, dirs: list[Path]) -> Path:
    for directory in dirs:
        candidate = directory / f"{name}.toml"
        if candidate.is_file():
            return candidate
    searched = ", ".join(str(d) for d in dirs)
    raise ProfileError(f"unknown preset '{name}' (searched: {searched})")


def resolve_preset(name: str, dirs: list[Path] | None = None) -> dict[str, Any]:
    search = dirs if dirs is not None else preset_dirs()
    chain: list[dict[str, Any]] = []
    seen: list[str] = []
    current: str | None = name
    while current:
        if current in seen:
            raise ProfileError(f"preset cycle: {' -> '.join([*seen, current])}")
        seen.append(current)
        layer = read_toml(_find_preset(current, search))
        chain.append(layer)
        current = layer.get("extends")
    resolved: dict[str, Any] = {}
    for layer in reversed(chain):
        body = {k: v for k, v in layer.items() if k not in _PRESET_META_KEYS}
        resolved = deep_merge(resolved, body)
    return resolved


def apply_invariants(cfg: dict[str, Any]) -> tuple[dict[str, Any], tuple[str, ...]]:
    violations = tuple(
        f"{dotted}={_get(cfg, dotted)!r} ignored; invariant requires {required!r}"
        for dotted, required in INVARIANTS.items()
        if _get(cfg, dotted) is not None and _get(cfg, dotted) != required
    )
    return deep_merge(cfg, unflatten(INVARIANTS)), violations


def build_profile(raw: dict[str, Any], dirs: list[Path] | None = None) -> Profile:
    preset = raw.get("preset", DEFAULT_PRESET)
    priorities = tuple(raw.get("priorities", PRIORITIES))
    unknown = [p for p in priorities if p not in PRIORITIES]
    if unknown:
        raise ProfileError(f"unknown priorities: {unknown}; allowed: {list(PRIORITIES)}")
    overrides = raw.get("overrides", {})
    if not isinstance(overrides, dict):
        raise ProfileError("[overrides] must be a table")
    base = resolve_preset(preset, dirs)
    unknown_sections = sorted({k.split(".")[0] for k in overrides} - set(base))
    if unknown_sections:
        raise ProfileError(f"overrides target unknown sections: {unknown_sections}")
    config, violations = apply_invariants(deep_merge(base, unflatten(overrides)))
    critical = tuple(dict.fromkeys([*DEFAULT_CRITICAL_PATHS, *raw.get("critical_paths", [])]))
    return Profile(
        sekure_version=str(raw.get("sekure_version", "")),
        preset=preset,
        priorities=priorities,
        critical_paths=critical,
        team=bool(raw.get("team", False)),
        stack=dict(raw.get("stack", {})),
        features=dict(raw.get("features", {})),
        config=config,
        violations=violations,
    )


def load_profile(root: Path, dirs: list[Path] | None = None) -> Profile | None:
    path = paths.profile_path(root)
    if not path.is_file():
        return None
    return build_profile(read_toml(path), dirs)
```

- [ ] **Step 5: Run it and confirm it passes**

Run: `PYTEST tests/test_profile.py`
Expected: `13 passed`

- [ ] **Step 6: Commit**

```bash
git add sekure/presets sekure/profile.py tests/test_profile.py
git commit -m "feat: add presets and profile resolution with invariants"
```

---

### Task 5: Skill catalog parser

**Files:**
- Create: `sekure/skills.py`, `tests/test_skills.py`, `tests/conftest.py`

- [ ] **Step 1: Write the shared fixture and failing test**

`tests/conftest.py`:
```python
from pathlib import Path

import pytest

SKILLS = {
    "debug": (
        "Use when something is broken, erroring, or a test is failing. Not for new features.",
        "broken, error, failing test, bug",
        "",
    ),
    "build": (
        "Use when asked to build, add, or implement a feature. Not for fixing bugs.",
        "build, implement, add feature",
        "",
    ),
    "browser": (
        "Use when asked to test the page, check the UI, or take a screenshot. Not for API tests.",
        "test the page, check the ui, screenshot",
        "agent-browser",
    ),
}


def make_skill(root: Path, name: str, description: str, triggers: str, requires: str) -> None:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\nmetadata:\n"
        f'  triggers: "{triggers}"\n  requires: "{requires}"\n---\n\n# {name}\n\nBody.\n"
    )


@pytest.fixture
def skills_root(tmp_path: Path) -> Path:
    root = tmp_path / "skills"
    for name, (desc, triggers, requires) in SKILLS.items():
        make_skill(root, name, desc, triggers, requires)
    return root
```

`tests/test_skills.py`:
```python
import pytest

from sekure import skills


def test_parse_frontmatter_scalars_lists_quotes_and_metadata():
    text = (
        '---\nname: x\ndescription: "Use when: things"\nallowed: [a, \'b c\']\n'
        'metadata:\n  triggers: "a, b c"\n  requires: [z]\n---\nbody'
    )
    meta = skills.parse_frontmatter(text)
    assert meta == {
        "name": "x",
        "description": "Use when: things",
        "allowed": ["a", "b c"],
        "metadata": {"triggers": "a, b c", "requires": ["z"]},
    }


def test_indented_line_without_section_is_ignored():
    assert skills.parse_frontmatter("---\nname: x\n  stray: 1\n---\n") == {"name": "x"}


def test_parse_frontmatter_absent_returns_empty():
    assert skills.parse_frontmatter("# no frontmatter") == {}


def test_parse_frontmatter_unterminated_raises():
    with pytest.raises(skills.SkillError, match="unterminated"):
        skills.parse_frontmatter("---\nname: x\n")


def test_load_catalog_sorted_with_fields(skills_root):
    catalog = skills.load_catalog(skills_root)
    assert [s.name for s in catalog] == ["browser", "build", "debug"]
    browser = catalog[0]
    assert browser.requires == ("agent-browser",)
    assert "screenshot" in browser.triggers


def test_load_catalog_missing_dir_returns_empty(tmp_path):
    assert skills.load_catalog(tmp_path / "missing") == ()


def test_name_must_match_folder(skills_root):
    md = skills_root / "debug" / "SKILL.md"
    md.write_text(md.read_text().replace("name: debug", "name: other"))
    with pytest.raises(skills.SkillError, match="does not match folder"):
        skills.load_catalog(skills_root)


def test_description_required(skills_root):
    md = skills_root / "build" / "SKILL.md"
    md.write_text("---\nname: build\n---\nbody")
    with pytest.raises(skills.SkillError, match="description"):
        skills.load_catalog(skills_root)
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_skills.py`
Expected: FAIL (`ImportError: cannot import name 'skills'`).

- [ ] **Step 3: Implement**

`sekure/skills.py`:
```python
"""Parse SKILL.md frontmatter into an immutable catalog.

Sekure's own keys (triggers, requires) live under the standard `metadata:` map, because the
Agent Skills reference validator rejects unknown top-level keys. Values are comma-separated strings.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SkillError(ValueError):
    """Raised for malformed SKILL.md files."""


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    when_to_use: str
    triggers: tuple[str, ...]
    requires: tuple[str, ...]
    path: Path

    def listing_text(self) -> str:
        return f"{self.name}: {self.description} {self.when_to_use}".strip()


def parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        raise SkillError("unterminated frontmatter")
    meta: dict[str, Any] = {}
    section: dict[str, Any] | None = None
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.strip().partition(":")
        if not sep:
            continue
        if line[0].isspace():
            if section is not None:
                section[key.strip()] = _parse_value(value.strip())
            continue
        if value.strip():
            meta[key.strip()] = _parse_value(value.strip())
            section = None
        else:
            section = {}
            meta[key.strip()] = section
    return meta


def _parse_value(raw: str) -> Any:
    if raw.startswith("[") and raw.endswith("]"):
        return [_unquote(item.strip()) for item in raw[1:-1].split(",") if item.strip()]
    return _unquote(raw)


def _unquote(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return raw


def _csv(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        return ()
    return tuple(item.strip() for item in items if item.strip())


def load_skill(skill_md: Path) -> Skill:
    meta = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    folder = skill_md.parent.name
    name = meta.get("name", "")
    if name != folder:
        raise SkillError(f"{skill_md}: name '{name}' does not match folder '{folder}'")
    if not meta.get("description"):
        raise SkillError(f"{skill_md}: description is required")
    extra = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    return Skill(
        name=name,
        description=meta["description"],
        when_to_use=meta.get("when_to_use", ""),
        triggers=_csv(extra.get("triggers")),
        requires=_csv(extra.get("requires")),
        path=skill_md,
    )


def load_catalog(root: Path) -> tuple[Skill, ...]:
    if not root.is_dir():
        return ()
    return tuple(load_skill(p) for p in sorted(root.glob("*/SKILL.md")))
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_skills.py`
Expected: `8 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/skills.py tests/test_skills.py tests/conftest.py
git commit -m "feat: parse skill frontmatter into a catalog"
```

---

### Task 6: Prompt matcher

**Files:**
- Create: `sekure/matcher.py`, `tests/test_matcher.py`

- [ ] **Step 1: Write the failing test**

`tests/test_matcher.py`:
```python
import time

from sekure import matcher, skills


def index_for(skills_root):
    return matcher.build_index(skills.load_catalog(skills_root))


def test_matches_trigger_phrase(skills_root):
    hit = matcher.match("I have a failing test in login, help", index_for(skills_root))
    assert hit == matcher.Match(skill="debug", score=2)


def test_case_and_punctuation_insensitive(skills_root):
    hit = matcher.match("Can you CHECK the UI?!", index_for(skills_root))
    assert hit is not None and hit.skill == "browser"


def test_whole_words_only(skills_root):
    assert matcher.match("rebuilding cache", index_for(skills_root)) is None


def test_no_match_returns_none(skills_root):
    assert matcher.match("what time is it", index_for(skills_root)) is None


def test_tie_is_ambiguous(skills_root):
    assert matcher.match("build it, there's a bug", index_for(skills_root)) is None


def test_disabled_skills_skipped(skills_root):
    idx = index_for(skills_root)
    assert matcher.match("take a screenshot", idx, disabled=frozenset({"browser"})) is None


def test_fast_enough(skills_root):
    idx = index_for(skills_root)
    prompt = "please implement the feature " * 200
    start = time.perf_counter()
    for _ in range(100):
        matcher.match(prompt, idx)
    assert (time.perf_counter() - start) / 100 < 0.005
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_matcher.py`
Expected: FAIL (`ImportError: cannot import name 'matcher'`).

- [ ] **Step 3: Implement**

`sekure/matcher.py`:
```python
"""Keyword router: prompt -> likely skill. No LLM; silent unless unambiguous."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .skills import Skill

_NON_WORD = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Match:
    skill: str
    score: int


def normalize(text: str) -> str:
    return " " + _NON_WORD.sub(" ", text.lower()).strip() + " "


def build_index(catalog: Iterable[Skill]) -> tuple[tuple[str, str], ...]:
    pairs = {(normalize(t).strip(), s.name) for s in catalog for t in s.triggers}
    return tuple(sorted((p for p in pairs if p[0]), key=lambda p: (-len(p[0]), p)))


def match(prompt: str, index: tuple[tuple[str, str], ...], disabled: frozenset[str] = frozenset()) -> Match | None:
    text = normalize(prompt)
    scores: dict[str, int] = {}
    for trigger, skill in index:
        if skill not in disabled and f" {trigger} " in text:
            scores[skill] = scores.get(skill, 0) + len(trigger.split())
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return Match(skill=ranked[0][0], score=ranked[0][1])
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_matcher.py`
Expected: `7 passed`. Note that `"failing test"` contributes 2 words for the first test.

- [ ] **Step 5: Commit**

```bash
git add sekure/matcher.py tests/test_matcher.py
git commit -m "feat: add keyword prompt matcher"
```

---

### Task 7: Session state (off switch, current step)

**Files:**
- Create: `sekure/state.py`, `tests/test_state.py`

- [ ] **Step 1: Write the failing test**

`tests/test_state.py`:
```python
from sekure import state


def test_missing_state_is_default(tmp_path):
    assert state.read_state(tmp_path) == state.State()


def test_roundtrip(tmp_path):
    state.write_state(tmp_path, state.State(off=True, step="build"))
    assert state.read_state(tmp_path) == state.State(off=True, step="build")


def test_corrupt_state_is_default(tmp_path):
    (tmp_path / ".sekure").mkdir()
    (tmp_path / ".sekure" / "state.json").write_text("{nope")
    assert state.read_state(tmp_path) == state.State()


def test_is_off_env_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_OFF", "1")
    assert state.is_off(tmp_path)


def test_is_off_from_file(tmp_path, monkeypatch):
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    state.write_state(tmp_path, state.State(off=True))
    assert state.is_off(tmp_path)


def test_with_changes_returns_new_object():
    original = state.State()
    changed = original.with_changes(step="verify")
    assert original.step == "" and changed.step == "verify"
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_state.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/state.py`:
```python
"""Per-project runtime state in .sekure/state.json (not committed)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import paths


@dataclass(frozen=True)
class State:
    off: bool = False
    step: str = ""

    def with_changes(self, **changes: object) -> "State":
        return replace(self, **changes)


def read_state(root: Path) -> State:
    try:
        data = json.loads(paths.state_path(root).read_text(encoding="utf-8"))
        return State(off=bool(data.get("off", False)), step=str(data.get("step", "")))
    except (OSError, ValueError, AttributeError):
        return State()


def write_state(root: Path, new_state: State) -> None:
    target = paths.state_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(new_state)), encoding="utf-8")
    os.replace(tmp, target)


def is_off(root: Path) -> bool:
    return os.environ.get("SEKURE_OFF") == "1" or read_state(root).off
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_state.py`
Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/state.py tests/test_state.py
git commit -m "feat: add session state with off switch"
```

---

### Task 8: Doctor (tool registry, parallel probes, cache)

**Files:**
- Create: `sekure/deps.toml`, `sekure/doctor.py`, `tests/test_doctor.py`

- [ ] **Step 1: Write the registry**

`sekure/deps.toml`. npm and uv installs are pinned exactly. Homebrew cannot pin formula versions, so brew tools install the latest release and record the version they were tested with. An empty `tested_version` means "not yet recorded"; Task 15 fills it in.
```toml
[tools.rtk]
check = ["rtk", "--version"]
install = [["brew", "install", "rtk"]]
license = "Apache-2.0 / BUSL-1.1"
used_by = ["token-saving"]
tested_version = ""

[tools.gitleaks]
check = ["gitleaks", "version"]
install = [["brew", "install", "gitleaks"]]
license = "MIT"
used_by = ["security"]
tested_version = ""

[tools.semgrep]
check = ["semgrep", "--version"]
install = [["brew", "install", "semgrep"]]
license = "LGPL-2.1 (engine); rules have their own license"
used_by = ["security"]
tested_version = ""

[tools.ruff]
check = ["ruff", "--version"]
install = [["uv", "tool", "install", "ruff==0.17.6"]]
license = "MIT"
used_by = ["slop"]
tested_version = "0.17.6"

[tools.osv-scanner]
check = ["osv-scanner", "--version"]
install = [["brew", "install", "osv-scanner"]]
license = "Apache-2.0"
used_by = ["security"]
tested_version = ""

[tools.skillspector]
check = ["skillspector", "--version"]
install = [["uv", "tool", "install", "--python", "3.13", "git+https://github.com/NVIDIA/skillspector.git@v2.13.7"]]
license = "Apache-2.0"
used_by = ["security"]
tested_version = "2.13.7"

[tools.agent-browser]
check = ["agent-browser", "--version"]
install = [["npm", "install", "-g", "agent-browser@0.45.0"], ["agent-browser", "install"]]
license = "Apache-2.0"
used_by = ["browser"]
tested_version = "0.45.0"
```

- [ ] **Step 2: Write the failing test**

`tests/test_doctor.py`:
```python
import json
import sys

from sekure import doctor


def fake_registry(tmp_path):
    script = tmp_path / "faketool"
    script.write_text(f"#!{sys.executable}\nprint('faketool version 2.4.1')\n")
    script.chmod(0o755)
    return {
        "faketool": doctor.Tool("faketool", (str(script), "--version"), ((),), "MIT", ("x",), ""),
        "ghost": doctor.Tool("ghost", ("definitely-not-installed-xyz", "--version"), ((),), "MIT", ("y",), ""),
    }


def test_load_registry_has_core_tools():
    reg = doctor.load_registry()
    assert {"rtk", "gitleaks", "semgrep", "ruff", "osv-scanner", "skillspector", "agent-browser"} <= set(reg)
    assert all(t.check and t.install and t.license for t in reg.values())


def test_probe_found_and_missing(tmp_path):
    results = doctor.probe_all(fake_registry(tmp_path))
    assert results["faketool"].ok and results["faketool"].version == "2.4.1"
    assert not results["ghost"].ok and results["ghost"].version == ""


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    results = doctor.probe_all(fake_registry(tmp_path))
    doctor.write_cache(results)
    cached = doctor.read_cache()
    assert cached == {"faketool": True, "ghost": False}
    assert "checked_at" in json.loads((tmp_path / "doctor.json").read_text())


def test_read_cache_missing_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    assert doctor.read_cache() is None


def test_npm_and_uv_installs_are_pinned():
    for tool in doctor.load_registry().values():
        for step in tool.install:
            if step[0] in ("npm", "uv"):
                assert any("==" in arg or ("@" in arg and not arg.startswith("@")) for arg in step[2:]), step


def test_missing_tools_helper():
    assert doctor.missing({"a": True, "b": False}, ("a", "b", "c")) == ("b",)
    assert doctor.missing(None, ("a",)) == ()
```

- [ ] **Step 3: Run it and confirm it fails**

Run: `PYTEST tests/test_doctor.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 4: Implement**

`sekure/doctor.py`:
```python
"""Probe external tools once; hooks read the cache, never probe on the hot path."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone

from . import paths

_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?")
PROBE_TIMEOUT_S = 5


@dataclass(frozen=True)
class Tool:
    name: str
    check: tuple[str, ...]
    install: tuple[tuple[str, ...], ...]
    license: str
    used_by: tuple[str, ...]
    tested_version: str


@dataclass(frozen=True)
class ProbeResult:
    name: str
    ok: bool
    version: str
    path: str


def load_registry() -> dict[str, Tool]:
    data = tomllib.loads((paths.package_dir() / "deps.toml").read_text(encoding="utf-8"))
    return {
        name: Tool(
            name=name,
            check=tuple(spec["check"]),
            install=tuple(tuple(step) for step in spec["install"]),
            license=spec["license"],
            used_by=tuple(spec.get("used_by", [])),
            tested_version=spec.get("tested_version", ""),
        )
        for name, spec in data["tools"].items()
    }


def probe(tool: Tool) -> ProbeResult:
    executable = shutil.which(tool.check[0])
    if executable is None:
        return ProbeResult(tool.name, False, "", "")
    try:
        out = subprocess.run(
            [executable, *tool.check[1:]],
            capture_output=True, text=True, timeout=PROBE_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ProbeResult(tool.name, False, "", executable)
    found = _VERSION.search(out.stdout + out.stderr)
    return ProbeResult(tool.name, out.returncode == 0, found.group(0) if found else "", executable)


def probe_all(registry: dict[str, Tool]) -> dict[str, ProbeResult]:
    with ThreadPoolExecutor(max_workers=max(1, len(registry))) as pool:
        return dict(zip(registry, pool.map(probe, registry.values())))


def write_cache(results: dict[str, ProbeResult]) -> None:
    target = paths.doctor_cache_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "tools": {n: {"ok": r.ok, "version": r.version, "path": r.path} for n, r in results.items()},
    }
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def read_cache() -> dict[str, bool] | None:
    try:
        data = json.loads(paths.doctor_cache_path().read_text(encoding="utf-8"))
        return {name: bool(info.get("ok")) for name, info in data["tools"].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def missing(cache: dict[str, bool] | None, required: tuple[str, ...]) -> tuple[str, ...]:
    if cache is None:
        return ()
    return tuple(name for name in required if name in cache and not cache[name])
```

- [ ] **Step 5: Run it and confirm it passes**

Run: `PYTEST tests/test_doctor.py`
Expected: `6 passed`. Note that `missing()` only reports tools the cache knows about, so a skill that requires an unregistered tool is never marked degraded by mistake.

- [ ] **Step 6: Commit**

```bash
git add sekure/deps.toml sekure/doctor.py tests/test_doctor.py
git commit -m "feat: add doctor with tool registry and cache"
```

---

### Task 9: Session context renderer

**Files:**
- Create: `sekure/context.py`, `tests/test_context.py`

- [ ] **Step 1: Write the failing test**

`tests/test_context.py`:
```python
from pathlib import Path

from sekure import context, profile, skills

BUILTIN = [Path(profile.__file__).parent / "presets"]


def make_profile(**raw):
    return profile.build_profile(raw, BUILTIN)


def test_unconfigured_nudges_onboarding(skills_root):
    text = context.render_session_context(None, skills.load_catalog(skills_root), None, False, "0.1.0")
    assert "not configured" in text and "onboard" in text


def test_configured_lists_preset_priorities_skills(skills_root):
    p = make_profile(sekure_version="0.1.0", preset="fortress", priorities=["security", "speed"])
    text = context.render_session_context(p, skills.load_catalog(skills_root), {"agent-browser": True}, False, "0.1.0")
    assert "preset fortress" in text and "security > speed" in text
    assert "build" in text and "debug" in text and "browser" in text
    assert "unavailable" not in text


def test_degraded_and_disabled_skills(skills_root):
    p = make_profile(sekure_version="0.1.0", features={"vault": True, "browser": True}, overrides={"skills.disabled": ["build"]})
    text = context.render_session_context(p, skills.load_catalog(skills_root), {"agent-browser": False}, False, "0.1.0")
    assert "browser (needs agent-browser)" in text
    assert " build" not in text.split("skills:")[1].split("\n")[0]


def test_off_version_mismatch_and_violations(skills_root):
    p = make_profile(sekure_version="0.0.9", overrides={"critical.model": "haiku"})
    text = context.render_session_context(p, skills.load_catalog(skills_root), None, True, "0.1.0")
    assert "OFF" in text
    assert "pins 0.0.9" in text
    assert "critical.model" in text
    assert "sekure doctor" in text


def test_stays_within_budget(skills_root):
    p = make_profile(sekure_version="0.1.0", critical_paths=[f"x{i}/**" for i in range(50)])
    text = context.render_session_context(p, skills.load_catalog(skills_root), None, True, "0.2.0")
    assert len(text) <= context.MAX_CHARS
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_context.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/context.py`:
```python
"""Render the SessionStart block: tiny, stable ordering, <=200 tokens."""
from __future__ import annotations

from typing import Sequence

from . import doctor
from .profile import Profile
from .skills import Skill

MAX_CHARS = 800  # 200 tokens at 4 chars/token
_SHOWN_CRITICAL = 5


def render_session_context(
    prof: Profile | None,
    catalog: Sequence[Skill],
    tool_cache: dict[str, bool] | None,
    off: bool,
    plugin_version: str,
) -> str:
    if prof is None:
        return (
            "sekure: not configured in this repo. Before other work, use the onboard skill "
            "(short interview -> .sekure/profile.toml)."
        )
    lines = [
        f"sekure {plugin_version} | preset {prof.preset} | priorities {' > '.join(prof.priorities)}",
        _critical_line(prof.critical_paths),
        "skills: " + _skills_line(catalog, prof.disabled_skills(), tool_cache),
        "flow: build -> verify -> review. Critical paths: opus + security review; 4by1 on high-stakes calls.",
    ]
    if off:
        lines.append("sekure OFF: warnings, hints and auto-panels paused; hard blocks still on.")
    if prof.sekure_version and prof.sekure_version != plugin_version:
        lines.append(f"sekure: project pins {prof.sekure_version}, plugin is {plugin_version}; run `sekure update`.")
    if prof.violations:
        lines.append("sekure: ignored overrides: " + "; ".join(prof.violations))
    if tool_cache is None:
        lines.append("sekure: tools unchecked; run `sekure doctor`.")
    return _clip("\n".join(lines))


def _critical_line(critical: Sequence[str]) -> str:
    shown = ", ".join(critical[:_SHOWN_CRITICAL])
    extra = len(critical) - _SHOWN_CRITICAL
    return f"critical: {shown}" + (f" (+{extra} more)" if extra > 0 else "")


def _skills_line(catalog: Sequence[Skill], disabled: frozenset[str], cache: dict[str, bool] | None) -> str:
    parts = []
    for skill in catalog:
        if skill.name in disabled:
            continue
        gone = doctor.missing(cache, skill.requires)
        parts.append(f"{skill.name} (needs {', '.join(gone)})" if gone else skill.name)
    return ", ".join(parts) if parts else "(none)"


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[: MAX_CHARS - 3] + "..."
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_context.py`
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/context.py tests/test_context.py
git commit -m "feat: render compact session context"
```

---

### Task 10: Token budget

**Files:**
- Create: `sekure/budget.py`, `tests/test_budget.py`

- [ ] **Step 1: Write the failing test**

`tests/test_budget.py`:
```python
from sekure import budget


def test_estimate_tokens_rounds_up():
    assert budget.estimate_tokens("") == 0
    assert budget.estimate_tokens("abcde") == 2


def test_measure_counts_agents_md_and_descriptions(tmp_path, skills_root):
    (tmp_path / "AGENTS.md").write_text("x" * 400 + "\n")
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "scout.md").write_text("---\nname: scout\ndescription: " + "d" * 40 + "\n---\nbody " * 100)
    report = budget.measure(tmp_path / "AGENTS.md", skills_root, agents, "s" * 80)
    assert report.agents_md == 101
    assert report.session_start == 20
    assert report.descriptions > 10
    assert report.total == report.agents_md + report.descriptions + report.session_start
    assert report.violations() == []


def test_violations_reported(tmp_path, skills_root):
    (tmp_path / "AGENTS.md").write_text("line\n" * 150)
    report = budget.measure(tmp_path / "AGENTS.md", skills_root, tmp_path / "none", "s" * 4000)
    problems = " ".join(report.violations())
    assert "agents_md_lines" in problems and "session_start" in problems


def test_missing_files_count_zero(tmp_path):
    report = budget.measure(tmp_path / "AGENTS.md", tmp_path / "s", tmp_path / "a", "")
    assert report.total == 0
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_budget.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/budget.py`:
```python
"""Always-on token budget (spec 4). chars/4 is a conservative proxy."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .skills import load_catalog, parse_frontmatter

CHARS_PER_TOKEN = 4
LIMITS = {"agents_md": 1500, "agents_md_lines": 100, "descriptions": 2000, "session_start": 200, "total": 4000}


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class BudgetReport:
    agents_md: int
    agents_md_lines: int
    descriptions: int
    session_start: int

    @property
    def total(self) -> int:
        return self.agents_md + self.descriptions + self.session_start

    def violations(self, limits: dict[str, int] = LIMITS) -> list[str]:
        values = {
            "agents_md": self.agents_md,
            "agents_md_lines": self.agents_md_lines,
            "descriptions": self.descriptions,
            "session_start": self.session_start,
            "total": self.total,
        }
        return [f"{key}: {values[key]} > {limit}" for key, limit in limits.items() if values[key] > limit]


def measure(agents_md: Path, skills_root: Path, agents_root: Path, session_sample: str) -> BudgetReport:
    core = agents_md.read_text(encoding="utf-8") if agents_md.is_file() else ""
    skill_text = " ".join(s.listing_text() for s in load_catalog(skills_root))
    agent_text = " ".join(
        f"{meta.get('name', '')}: {meta.get('description', '')}"
        for meta in (parse_frontmatter(p.read_text(encoding="utf-8")) for p in sorted(agents_root.glob("*.md")))
    ) if agents_root.is_dir() else ""
    return BudgetReport(
        agents_md=estimate_tokens(core),
        agents_md_lines=len(core.splitlines()),
        descriptions=estimate_tokens(skill_text + " " + agent_text) if (skill_text or agent_text) else 0,
        session_start=estimate_tokens(session_sample),
    )
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_budget.py`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/budget.py tests/test_budget.py
git commit -m "feat: measure always-on token budget"
```

---

### Task 11: Project detection

**Files:**
- Create: `sekure/detect.py`, `tests/test_detect.py`

- [ ] **Step 1: Write the failing test**

`tests/test_detect.py`:
```python
import json

from sekure import detect


def test_detects_ts_next_vitest(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"next": "15", "react": "19"},
        "devDependencies": {"typescript": "5", "vitest": "3", "@playwright/test": "1"},
    }))
    stack = detect.detect_stack(tmp_path)
    assert stack.languages == ("typescript",)
    assert {"next", "react"} <= set(stack.frameworks)
    assert {"vitest", "playwright"} <= set(stack.test)
    assert stack.has_ui


def test_detects_python_fastapi_pytest(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi>=0.110"]\n[dependency-groups]\ndev = ["pytest"]\n')
    stack = detect.detect_stack(tmp_path)
    assert stack.languages == ("python",)
    assert stack.frameworks == ("fastapi",)
    assert stack.test == ("pytest",)
    assert not stack.has_ui


def test_invalid_package_json_is_ignored(tmp_path):
    (tmp_path / "package.json").write_text("{broken")
    assert detect.detect_stack(tmp_path).languages == ("javascript",)


def test_critical_paths_skip_defaults_and_vendor_dirs(tmp_path):
    for d in ("src/auth", "src/ledger/payouts", "node_modules/x/auth", "app/money"):
        (tmp_path / d).mkdir(parents=True)
    found = detect.detect_critical_paths(tmp_path)
    assert "src/ledger/payouts/**" in found
    assert not any(p.startswith("node_modules") for p in found)
    assert "src/auth/**" not in found  # already covered by **/auth/**
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_detect.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/detect.py`:
```python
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
        children = sorted(p for p in directory.iterdir() if p.is_dir() and p.name not in SKIP_DIRS)
    except OSError:
        return
    for child in children:
        yield child
        yield from _walk_dirs(child, depth + 1)
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_detect.py`
Expected: `4 passed`. Note that `src/auth` is covered by `**/auth/**` via fnmatch, where `*` matches across `/`.

- [ ] **Step 5: Commit**

```bash
git add sekure/detect.py tests/test_detect.py
git commit -m "feat: detect stack and extra critical paths"
```

---

### Task 12: Onboarding writer (plan → diff → apply)

**Files:**
- Create: `sekure/onboard.py`, `tests/test_onboard.py`

- [ ] **Step 1: Write the failing test**

`tests/test_onboard.py`:
```python
import json
import tomllib
from pathlib import Path

import pytest

from sekure import onboard, profile

BUILTIN = [Path(profile.__file__).parent / "presets"]
CORE = "# Sekure core rules\n- rule one\n"


def answers(**over):
    base = dict(preset="balanced", priorities=["security", "speed"], critical_paths=["src/ledger/**"],
                team=False, vault=True, browser=False,
                stack={"languages": ["python"], "frameworks": [], "test": ["pytest"]})
    return onboard.Answers(**{**base, **over})


def plan(root, **over):
    return onboard.plan_changes(root, answers(**over), CORE, "0.1.0", BUILTIN)


def test_fresh_repo_creates_expected_files(tmp_path):
    changes = plan(tmp_path)
    names = {c.path.relative_to(tmp_path).as_posix() for c in changes}
    assert {".sekure/profile.toml", "AGENTS.md", "CLAUDE.md", "docs/brain/index.md",
            ".claude/settings.json", ".gitignore"} <= names
    onboard.apply_changes(changes)
    prof = tomllib.loads((tmp_path / ".sekure/profile.toml").read_text())
    assert prof["preset"] == "balanced" and prof["features"]["browser"] is False
    assert "Skill(sekure:browser)" in json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]["deny"]
    assert (tmp_path / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert ".sekure/state.json" in (tmp_path / ".gitignore").read_text()


def test_idempotent(tmp_path):
    onboard.apply_changes(plan(tmp_path))
    assert plan(tmp_path) == []


def test_preserves_existing_agents_md_and_replaces_block(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Mine\nkeep me\n")
    onboard.apply_changes(plan(tmp_path))
    first = (tmp_path / "AGENTS.md").read_text()
    assert first.startswith("# Mine\nkeep me\n") and onboard.BEGIN in first
    onboard.apply_changes(onboard.plan_changes(tmp_path, answers(), "# v2 rules\n", "0.1.0", BUILTIN))
    second = (tmp_path / "AGENTS.md").read_text()
    assert "v2 rules" in second and "rule one" not in second and second.count(onboard.BEGIN) == 1


def test_existing_claude_md_gets_import_appended(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("# Project\n")
    onboard.apply_changes(plan(tmp_path))
    assert (tmp_path / "CLAUDE.md").read_text() == "# Project\n\n@AGENTS.md\n"


def test_settings_merge_preserves_existing(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(rm:*)"]}, "x": 1}))
    onboard.apply_changes(plan(tmp_path))
    data = json.loads((tmp_path / ".claude/settings.json").read_text())
    assert data["x"] == 1 and data["permissions"]["deny"] == ["Bash(rm:*)", "Skill(sekure:browser)"]


def test_retune_reenables_skill(tmp_path):
    onboard.apply_changes(plan(tmp_path, browser=False))
    onboard.apply_changes(plan(tmp_path, browser=True))
    deny = json.loads((tmp_path / ".claude/settings.json").read_text())["permissions"]["deny"]
    assert "Skill(sekure:browser)" not in deny


def test_invalid_settings_json_refuses(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text("{bad")
    with pytest.raises(onboard.OnboardError, match="settings.json"):
        plan(tmp_path)


def test_existing_vault_files_untouched(tmp_path):
    (tmp_path / "docs/brain").mkdir(parents=True)
    (tmp_path / "docs/brain/index.md").write_text("mine")
    onboard.apply_changes(plan(tmp_path))
    assert (tmp_path / "docs/brain/index.md").read_text() == "mine"


def test_no_vault_no_brain(tmp_path):
    names = {c.path.name for c in plan(tmp_path, vault=False)}
    assert "index.md" not in names


def test_invalid_answers_rejected(tmp_path):
    with pytest.raises(profile.ProfileError):
        plan(tmp_path, preset="nope")


def test_answers_from_json_validates_keys():
    with pytest.raises(onboard.OnboardError, match="unknown"):
        onboard.Answers.from_dict({"preset": "balanced", "hack": 1})


def test_render_diff_shows_paths(tmp_path):
    diff = onboard.render_diff(plan(tmp_path), tmp_path)
    assert "+++ .sekure/profile.toml" in diff and "+preset = \"balanced\"" in diff
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_onboard.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/onboard.py`:
```python
"""Turn interview answers into file changes. Diff first; apply only on confirmation."""
from __future__ import annotations

import difflib
import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from . import paths
from .profile import PRIORITIES, build_profile
from .tomlw import dumps

BEGIN = "<!-- sekure:begin -->"
END = "<!-- sekure:end -->"
IMPORT_LINE = "@AGENTS.md"
GITIGNORE_LINE = ".sekure/state.json"
SKILL_RULE_PREFIX = "Skill(sekure:"
BRAIN_FILES = {
    "docs/brain/index.md": "# Project brain\n\nIndex of what this project knows. Agents read this first, then open only the notes they need.\n\n- [[architecture]]\n- decisions/: one note per decision (`YYYY-MM-DD title.md`)\n- gotchas/: traps and their fixes\n",
    "docs/brain/architecture.md": "# Architecture\n\nHow the system fits together. Keep it short and current.\n",
    "docs/brain/decisions/README.md": "# Decisions\n\nOne note per decision: what, why, options considered, when to revisit.\n",
    "docs/brain/gotchas/README.md": "# Gotchas\n\nOne note per trap: symptom, cause, fix.\n",
}


class OnboardError(ValueError):
    """Raised when onboarding cannot proceed safely."""


@dataclass(frozen=True)
class Answers:
    preset: str = "balanced"
    priorities: list[str] = field(default_factory=lambda: list(PRIORITIES))
    critical_paths: list[str] = field(default_factory=list)
    team: bool = False
    vault: bool = True
    browser: bool = False
    stack: dict[str, Any] = field(default_factory=dict)
    overrides: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Answers":
        allowed = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise OnboardError(f"unknown answer keys: {unknown}")
        return cls(**data)


@dataclass(frozen=True)
class Change:
    path: Path
    before: str | None
    after: str


def profile_document(ans: Answers, version: str) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "sekure_version": version,
        "preset": ans.preset,
        "priorities": list(ans.priorities),
        "critical_paths": list(ans.critical_paths),
        "team": ans.team,
        "stack": dict(ans.stack),
        "features": {"vault": ans.vault, "browser": ans.browser, "context_mode": False, "rtk": True},
    }
    if ans.overrides:
        doc["overrides"] = dict(ans.overrides)
    return doc


def plan_changes(root: Path, ans: Answers, core_rules: str, version: str, preset_dirs: list[Path] | None = None) -> list[Change]:
    doc = profile_document(ans, version)
    prof = build_profile(doc, preset_dirs)
    candidates = [
        _change(paths.profile_path(root), dumps(doc)),
        _agents_md(root / "AGENTS.md", core_rules),
        _claude_md(root / "CLAUDE.md"),
        _gitignore(root / ".gitignore"),
        _settings(root / ".claude" / "settings.json", sorted(prof.disabled_skills())),
    ]
    if ans.vault:
        candidates += [_create_only(root / rel, text) for rel, text in BRAIN_FILES.items()]
    return [c for c in candidates if c is not None and c.before != c.after]


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _change(path: Path, after: str) -> Change:
    return Change(path, _read(path), after)


def _create_only(path: Path, text: str) -> Change | None:
    return None if path.exists() else Change(path, None, text)


def _agents_md(path: Path, core_rules: str) -> Change:
    before = _read(path)
    block = f"{BEGIN}\n{core_rules.rstrip()}\n{END}\n"
    if before is None:
        return Change(path, None, block)
    if BEGIN in before and END in before:
        head, rest = before.split(BEGIN, 1)
        tail = rest.split(END, 1)[1].lstrip("\n")
        return Change(path, before, head + block + tail)
    return Change(path, before, before.rstrip("\n") + "\n\n" + block)


def _claude_md(path: Path) -> Change:
    before = _read(path)
    if before is None:
        return Change(path, None, IMPORT_LINE + "\n")
    if IMPORT_LINE in before:
        return Change(path, before, before)
    return Change(path, before, before.rstrip("\n") + "\n\n" + IMPORT_LINE + "\n")


def _gitignore(path: Path) -> Change:
    before = _read(path) or ""
    if GITIGNORE_LINE in before.splitlines():
        return Change(path, _read(path), before)
    prefix = before if not before or before.endswith("\n") else before + "\n"
    return Change(path, _read(path), prefix + GITIGNORE_LINE + "\n")


def _settings(path: Path, disabled: list[str]) -> Change | None:
    before = _read(path)
    if not disabled and before is None:
        return None
    try:
        data = json.loads(before) if before else {}
    except ValueError as exc:
        raise OnboardError(f"{path}: invalid JSON, fix it before onboarding ({exc})") from exc
    perms = data.get("permissions", {})
    deny = list(perms.get("deny", []))
    kept = [rule for rule in deny if not rule.startswith(SKILL_RULE_PREFIX)]
    merged = kept + [f"{SKILL_RULE_PREFIX}{name})" for name in disabled]
    if merged == deny:
        return Change(path, before, before or "")
    new_data = {**data, "permissions": {**perms, "deny": merged}}
    return Change(path, before, json.dumps(new_data, indent=2) + "\n")


def render_diff(changes: list[Change], root: Path) -> str:
    chunks = []
    for change in changes:
        rel = change.path.relative_to(root).as_posix()
        chunks.extend(difflib.unified_diff(
            (change.before or "").splitlines(keepends=True),
            change.after.splitlines(keepends=True),
            fromfile="/dev/null" if change.before is None else rel,
            tofile=rel,
        ))
    return "".join(chunks)


def apply_changes(changes: list[Change]) -> None:
    for change in changes:
        change.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = change.path.with_name(change.path.name + ".sekure-tmp")
        tmp.write_text(change.after, encoding="utf-8")
        os.replace(tmp, change.path)
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_onboard.py`
Expected: `12 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/onboard.py tests/test_onboard.py
git commit -m "feat: add diff-first onboarding writer"
```

---

### Task 13: Status line

**Files:**
- Create: `sekure/statusline.py`, `tests/test_statusline.py`

- [ ] **Step 1: Write the failing test**

`tests/test_statusline.py`:
```python
from pathlib import Path

from sekure import profile, state, statusline

BUILTIN = [Path(profile.__file__).parent / "presets"]


def test_unconfigured():
    assert statusline.render(None, state.State(), None, None) == "sekure ▸ not configured"


def test_full_line():
    p = profile.build_profile({"preset": "fortress"}, BUILTIN)
    line = statusline.render(p, state.State(step="verify"), 1.234, {"gitleaks": False, "rtk": True})
    assert line == "sekure ▸ fortress ▸ verify ▸ $1.23 ▸ degraded: gitleaks"


def test_off_and_idle():
    p = profile.build_profile({}, BUILTIN)
    assert statusline.render(p, state.State(off=True), None, None) == "sekure ▸ balanced ▸ idle ▸ OFF"


def test_cost_from_payload():
    assert statusline.cost_from({"cost": {"total_cost_usd": 0.5}}) == 0.5
    assert statusline.cost_from({}) is None
    assert statusline.cost_from({"cost": "weird"}) is None


def test_cwd_from_payload(tmp_path):
    assert statusline.cwd_from({"workspace": {"current_dir": str(tmp_path)}}) == tmp_path
    assert statusline.cwd_from({"cwd": str(tmp_path)}) == tmp_path
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_statusline.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/statusline.py`:
```python
"""Status line text. Claude Code pipes session JSON on stdin; we print one line."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .profile import Profile
from .state import State

SEP = " ▸ "


def render(prof: Profile | None, st: State, cost: float | None, tools: dict[str, bool] | None) -> str:
    if prof is None:
        return f"sekure{SEP}not configured"
    parts = ["sekure", prof.preset, st.step or "idle"]
    if cost is not None:
        parts.append(f"${cost:.2f}")
    if st.off:
        parts.append("OFF")
    degraded = sorted(name for name, ok in (tools or {}).items() if not ok)
    if degraded:
        parts.append("degraded: " + ", ".join(degraded))
    return SEP.join(parts)


def cost_from(payload: dict[str, Any]) -> float | None:
    cost = payload.get("cost")
    if isinstance(cost, dict) and isinstance(cost.get("total_cost_usd"), (int, float)):
        return float(cost["total_cost_usd"])
    return None


def cwd_from(payload: dict[str, Any]) -> Path:
    workspace = payload.get("workspace")
    current = workspace.get("current_dir") if isinstance(workspace, dict) else None
    return Path(current or payload.get("cwd") or os.getcwd())
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_statusline.py`
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/statusline.py tests/test_statusline.py
git commit -m "feat: add status line renderer"
```

---

### Task 14: Hooks (entry points, wiring, contract tests)

**Files:**
- Create: `sekure/hook_entry.py`, `hooks/session_start.py`, `hooks/prompt_hint.py`, `hooks/hooks.json`
- Create: `tests/test_hook_entry.py`, `tests/test_hooks_contract.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_hook_entry.py`:
```python
import io
import json

from sekure import hook_entry, onboard
from sekure.tomlw import dumps


def run(fn, payload):
    out = io.StringIO()
    code = fn(io.StringIO(json.dumps(payload)), out)
    return code, out.getvalue()


def configure(root):
    doc = onboard.profile_document(onboard.Answers(), "0.1.0")
    (root / ".sekure").mkdir()
    (root / ".sekure/profile.toml").write_text(dumps(doc))


def test_session_start_unconfigured(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    code, out = run(hook_entry.session_start, {"cwd": str(tmp_path), "source": "startup"})
    data = json.loads(out)
    assert code == 0
    assert data["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "not configured" in data["hookSpecificOutput"]["additionalContext"]


def test_session_start_profile_error_is_reported(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    (tmp_path / ".sekure").mkdir()
    (tmp_path / ".sekure/profile.toml").write_text('preset = "nope"\n')
    _, out = run(hook_entry.session_start, {"cwd": str(tmp_path)})
    assert "profile error" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_session_start_garbage_stdin_never_crashes(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path))
    out = io.StringIO()
    assert hook_entry.session_start(io.StringIO("not json"), out) == 0


def test_prompt_hint_match(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    configure(tmp_path)
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "there is a bug in login"})
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    assert ctx == "sekure: likely skill -> debug"


def test_prompt_hint_silent_when_off_or_unconfigured(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "bug"})
    assert out == ""
    configure(tmp_path)
    monkeypatch.setenv("SEKURE_OFF", "1")
    _, out = run(hook_entry.prompt_hint, {"cwd": str(tmp_path), "prompt": "bug"})
    assert out == ""


def test_statusline_entry(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    configure(tmp_path)
    _, out = run(hook_entry.statusline, {"cwd": str(tmp_path), "cost": {"total_cost_usd": 2}})
    assert out.strip() == "sekure ▸ balanced ▸ idle ▸ $2.00"
```

`tests/test_hooks_contract.py`:
```python
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SLACK = float(os.environ.get("SEKURE_LATENCY_SLACK", "1.0"))


def call(script, payload, env_extra):
    env = {**os.environ, **env_extra}
    start = time.perf_counter()
    proc = subprocess.run([sys.executable, "-I", str(ROOT / "hooks" / script)],
                          input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=10)
    return proc, time.perf_counter() - start


@pytest.mark.parametrize("script,budget", [("session_start.py", 0.3), ("prompt_hint.py", 0.3)])
def test_hook_runs_isolated_within_budget(tmp_path, skills_root, script, budget):
    env = {"SEKURE_SKILLS_DIR": str(skills_root), "SEKURE_HOME": str(tmp_path / "home")}
    proc, elapsed = call(script, {"cwd": str(tmp_path), "prompt": "fix this bug"}, env)
    assert proc.returncode == 0, proc.stderr
    assert elapsed < budget * SLACK, f"{script} took {elapsed:.3f}s"
    if proc.stdout:
        assert "hookSpecificOutput" in json.loads(proc.stdout)


@pytest.mark.parametrize("script", ["session_start.py", "prompt_hint.py"])
def test_hook_survives_broken_package(tmp_path, script):
    fake = tmp_path / "plugin"
    (fake / "hooks").mkdir(parents=True)
    (fake / "sekure").mkdir()
    (fake / "sekure" / "__init__.py").write_text("")
    (fake / "sekure" / "hook_entry.py").write_text("import module_that_does_not_exist\n")
    (fake / "hooks" / script).write_text((ROOT / "hooks" / script).read_text())
    proc = subprocess.run([sys.executable, "-I", str(fake / "hooks" / script)],
                          input="{}", capture_output=True, text=True, timeout=10)
    assert proc.returncode == 0 and proc.stderr == ""
    if script == "session_start.py":
        assert "Python >= 3.11" in json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def test_hooks_json_wiring():
    data = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    for event in ("SessionStart", "UserPromptSubmit"):
        entry = data["hooks"][event][0]["hooks"][0]
        assert entry["type"] == "command" and "python3 -I" in entry["command"]
        assert "${CLAUDE_PLUGIN_ROOT}" in entry["command"] and entry["timeout"] <= 2
```

The 300 ms budget covers interpreter start-up, which dominates. The prompt hook's 50 ms spec budget applies to the matching work, which `test_matcher.py::test_fast_enough` enforces.

- [ ] **Step 2: Run them and confirm they fail**

Run: `PYTEST tests/test_hook_entry.py tests/test_hooks_contract.py`
Expected: FAIL (`ImportError`, missing hook files).

- [ ] **Step 3: Implement**

`sekure/hook_entry.py`:
```python
"""Hook I/O. Every entry point returns 0 and never raises: hooks must not break sessions."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, TextIO

from . import __version__, context, doctor, matcher, paths, skills, state
from . import statusline as statusline_mod
from .profile import Profile, ProfileError, load_profile

_log = logging.getLogger("sekure.hooks")


def _setup_logging() -> None:
    if _log.handlers:
        return
    try:
        paths.log_path().parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.FileHandler(paths.log_path(), encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    _log.addHandler(handler)


def _guard(fn: Callable[[dict[str, Any], TextIO], None]) -> Callable[[TextIO, TextIO], int]:
    def runner(stdin: TextIO, stdout: TextIO) -> int:
        _setup_logging()
        try:
            payload = json.loads(stdin.read() or "{}")
            fn(payload if isinstance(payload, dict) else {}, stdout)
        except Exception:  # noqa: BLE001 - hooks must fail open and log, never crash the session
            _log.exception("hook %s failed", fn.__name__)
        return 0
    return runner


def _root(payload: dict[str, Any]) -> Path:
    return paths.find_project_root(Path(payload.get("cwd") or Path.cwd()))


def _emit(stdout: TextIO, event: str, text: str) -> None:
    stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def _load(root: Path) -> tuple[Profile | None, str | None]:
    try:
        return load_profile(root), None
    except ProfileError as exc:
        return None, str(exc)


@_guard
def session_start(payload: dict[str, Any], stdout: TextIO) -> None:
    root = _root(payload)
    prof, error = _load(root)
    if error:
        _emit(stdout, "SessionStart", f"sekure: profile error, fix .sekure/profile.toml: {error}"[:800])
        return
    text = context.render_session_context(
        prof, skills.load_catalog(paths.skills_dir()), doctor.read_cache(), state.is_off(root), __version__
    )
    _emit(stdout, "SessionStart", text)


@_guard
def prompt_hint(payload: dict[str, Any], stdout: TextIO) -> None:
    root = _root(payload)
    if state.is_off(root):
        return
    prof, _ = _load(root)
    if prof is None or not prof.config.get("matcher", {}).get("enabled", True):
        return
    index = matcher.build_index(skills.load_catalog(paths.skills_dir()))
    hit = matcher.match(str(payload.get("prompt", "")), index, prof.disabled_skills())
    if hit:
        _emit(stdout, "UserPromptSubmit", f"sekure: likely skill -> {hit.skill}")


@_guard
def statusline_hook(payload: dict[str, Any], stdout: TextIO) -> None:
    root = paths.find_project_root(statusline_mod.cwd_from(payload))
    prof, _ = _load(root)
    stdout.write(statusline_mod.render(prof, state.read_state(root), statusline_mod.cost_from(payload), doctor.read_cache()) + "\n")


statusline = statusline_hook  # public name used by the CLI
```

`hooks/session_start.py`:
```python
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import session_start
except Exception:  # noqa: BLE001 - e.g. python3 < 3.11 has no tomllib; never break the session
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": "sekure: disabled, needs Python >= 3.11 as `python3`.",
    }}))
    raise SystemExit(0)

raise SystemExit(session_start(sys.stdin, sys.stdout))
```

`hooks/prompt_hint.py`:
```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from sekure.hook_entry import prompt_hint
except Exception:  # noqa: BLE001 - session_start already reports the problem once
    raise SystemExit(0)

raise SystemExit(prompt_hint(sys.stdin, sys.stdout))
```

`hooks/hooks.json`:
```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {"type": "command", "command": "python3 -I \"${CLAUDE_PLUGIN_ROOT}/hooks/session_start.py\"", "timeout": 2}
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {"type": "command", "command": "python3 -I \"${CLAUDE_PLUGIN_ROOT}/hooks/prompt_hint.py\"", "timeout": 1}
        ]
      }
    ]
  }
}
```

- [ ] **Step 4: Run them and confirm they pass**

Run: `PYTEST tests/test_hook_entry.py tests/test_hooks_contract.py`
Expected: `11 passed`

- [ ] **Step 5: Commit**

```bash
git add sekure/hook_entry.py hooks/ tests/test_hook_entry.py tests/test_hooks_contract.py
git commit -m "feat: add session-start and prompt-hint hooks"
```

---

### Task 15: Installer (`setup`) and statusLine settings merge

**Files:**
- Create: `sekure/installer.py`, `tests/test_installer.py`
- Modify: `sekure/deps.toml` (fill `tested_version` for installed tools)

- [ ] **Step 1: Write the failing test**

`tests/test_installer.py`:
```python
import json

from sekure import doctor, installer


def tools():
    return {
        "a": doctor.Tool("a", ("a", "--version"), (("brew", "install", "a"),), "MIT", (), ""),
        "b": doctor.Tool("b", ("b", "--version"), (("npm", "i", "-g", "b"), ("b", "install")), "MIT", (), ""),
    }


def test_install_plan_only_missing():
    probes = {"a": doctor.ProbeResult("a", True, "1.0", "/x/a"), "b": doctor.ProbeResult("b", False, "", "")}
    assert installer.install_plan(tools(), probes) == [("npm", "i", "-g", "b"), ("b", "install")]


def test_install_plan_never_uses_shell_pipes():
    for tool in doctor.load_registry().values():
        for step in tool.install:
            assert "|" not in step and "curl" not in step and "bash" not in step


def test_run_plan_stops_on_failure():
    calls = []

    def runner(argv):
        calls.append(argv)
        return 1

    assert installer.run_plan([("x",), ("y",)], runner) == ("x",)
    assert calls == [("x",)]


def test_statusline_merge_adds_when_absent(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "opus"}))
    change = installer.statusline_change(settings)
    data = json.loads(change.after)
    assert data["statusLine"] == installer.statusline_setting() and data["model"] == "opus"
    assert data["statusLine"]["command"].endswith('bin/sekure" statusline')


def test_statusline_merge_respects_existing(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"statusLine": {"type": "command", "command": "mine"}}))
    assert installer.statusline_change(settings) is None


def test_statusline_missing_file(tmp_path):
    change = installer.statusline_change(tmp_path / "settings.json")
    assert change.before is None and "statusLine" in change.after
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_installer.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/installer.py`:
```python
"""One-time machine setup: install missing pinned tools; offer the status line."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Callable

from . import paths
from .doctor import ProbeResult, Tool
from .onboard import Change, OnboardError



def statusline_setting() -> dict[str, str]:
    # The status line runs outside the Bash tool, where the plugin's bin/ is not on PATH,
    # so it needs an absolute path. Known limitation: re-run `sekure setup --statusline`
    # after a plugin update moves the install directory.
    return {"type": "command", "command": f'python3 -I "{paths.plugin_root() / "bin" / "sekure"}" statusline'}


def install_plan(registry: dict[str, Tool], probes: dict[str, ProbeResult]) -> list[tuple[str, ...]]:
    return [step for name, tool in registry.items() if not probes[name].ok for step in tool.install]


def default_runner(argv: tuple[str, ...]) -> int:
    return subprocess.run(list(argv), check=False).returncode


def run_plan(plan: list[tuple[str, ...]], runner: Callable[[tuple[str, ...]], int] = default_runner) -> tuple[str, ...] | None:
    for step in plan:
        if runner(step) != 0:
            return step
    return None


def statusline_change(settings: Path) -> Change | None:
    before = settings.read_text(encoding="utf-8") if settings.is_file() else None
    try:
        data = json.loads(before) if before else {}
    except ValueError as exc:
        raise OnboardError(f"{settings}: invalid JSON ({exc})") from exc
    if "statusLine" in data:
        return None
    return Change(settings, before, json.dumps({**data, "statusLine": statusline_setting()}, indent=2) + "\n")
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_installer.py`
Expected: `6 passed`

- [ ] **Step 5: Record the tested versions**

Run: `python3 -c "from sekure import doctor; r=doctor.probe_all(doctor.load_registry()); [print(n, v.ok, v.version) for n,v in r.items()]"`

For every tool that prints `True <version>`, set `tested_version = "<version>"` in `sekure/deps.toml`. Leave tools that aren't installed as `""` (unpinned, by the documented semantics). Re-run `PYTEST tests/test_doctor.py tests/test_installer.py` and expect all to pass.

- [ ] **Step 6: Commit**

```bash
git add sekure/installer.py tests/test_installer.py sekure/deps.toml
git commit -m "feat: add setup installer and status line merge"
```

---

### Task 16: CLI

**Files:**
- Create: `sekure/cli.py`, `tests/test_cli.py`

- [ ] **Step 1: Write the failing test**

`tests/test_cli.py`:
```python
import json
from pathlib import Path

import pytest

from sekure import cli, paths


@pytest.fixture
def env(tmp_path, skills_root, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SEKURE_SKILLS_DIR", str(skills_root))
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    core = tmp_path / "core.md"
    core.write_text("# core\n")
    monkeypatch.setattr(cli, "core_rules_path", lambda: core)
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


def test_version(capsys):
    assert cli.main(["version"]) == 0
    assert capsys.readouterr().out.strip() == "0.1.0"


def test_init_dry_run_then_apply(env, capsys, tmp_path):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"preset": "ship-fast", "browser": False}))
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 0
    assert "+++ .sekure/profile.toml" in capsys.readouterr().out
    assert not (env / ".sekure").exists()
    assert cli.main(["init", "--root", str(env), "--answers", str(answers), "--apply"]) == 0
    assert (env / ".sekure/profile.toml").is_file()
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 0
    assert "no changes" in capsys.readouterr().out


def test_init_bad_answers_exit_2(env, tmp_path, capsys):
    answers = tmp_path / "a.json"
    answers.write_text(json.dumps({"preset": "nope"}))
    assert cli.main(["init", "--root", str(env), "--answers", str(answers)]) == 2
    assert "unknown preset" in capsys.readouterr().err


def test_detect(env, capsys):
    (env / "pyproject.toml").write_text('[project]\ndependencies=["fastapi"]\n')
    assert cli.main(["detect", "--root", str(env)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["stack"]["languages"] == ["python"] and "critical_paths" in data


def test_off_on_step(env):
    assert cli.main(["off", "--root", str(env)]) == 0
    assert json.loads(paths.state_path(env).read_text())["off"] is True
    assert cli.main(["step", "verify", "--root", str(env)]) == 0
    assert cli.main(["on", "--root", str(env)]) == 0
    assert json.loads(paths.state_path(env).read_text()) == {"off": False, "step": "verify"}


def test_match(env, capsys):
    assert cli.main(["match", "fix this bug"]) == 0
    assert capsys.readouterr().out.strip() == "debug"


def test_budget_fails_on_violation(env, tmp_path, capsys):
    big = tmp_path / "AGENTS.md"
    big.write_text("x\n" * 200)
    assert cli.main(["budget", "--agents-md", str(big)]) == 1
    assert "agents_md_lines" in capsys.readouterr().out


def test_profile_show(env, tmp_path, capsys):
    answers = tmp_path / "a.json"
    answers.write_text("{}")
    cli.main(["init", "--root", str(env), "--answers", str(answers), "--apply"])
    capsys.readouterr()
    assert cli.main(["profile", "--root", str(env)]) == 0
    assert json.loads(capsys.readouterr().out)["config"]["critical"]["model"] == "opus"


def test_profile_missing_exit_1(env, capsys):
    assert cli.main(["profile", "--root", str(env)]) == 1
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_cli.py`
Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

`sekure/cli.py`:
```python
"""`sekure` command line. Exit codes: 0 ok, 1 check failed, 2 usage/input error."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, budget, context, detect, doctor, hook_entry, installer, matcher, onboard, paths, skills, state
from .profile import ProfileError, load_profile


def core_rules_path() -> Path:
    return paths.package_dir() / "templates" / "agents_core.md"


def _root(args: argparse.Namespace) -> Path:
    return paths.find_project_root(Path(args.root or Path.cwd()))


def cmd_version(_: argparse.Namespace) -> int:
    print(__version__)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    results = doctor.probe_all(doctor.load_registry())
    doctor.write_cache(results)
    if args.json:
        print(json.dumps({n: asdict(r) for n, r in results.items()}, indent=2))
    else:
        for name, r in results.items():
            print(f"{'ok ' if r.ok else 'MISSING'} {name} {r.version}")
    return 0 if all(r.ok for r in results.values()) else 1


def cmd_setup(args: argparse.Namespace) -> int:
    registry = doctor.load_registry()
    plan = installer.install_plan(registry, doctor.probe_all(registry))
    for step in plan:
        print("would run:" if not args.yes else "running:", " ".join(step))
    failed = installer.run_plan(plan) if args.yes else None
    if failed:
        print(f"failed: {' '.join(failed)}", file=sys.stderr)
        return 1
    if args.statusline:
        change = installer.statusline_change(Path.home() / ".claude" / "settings.json")
        if change is None:
            print("statusLine already set; chain `sekure statusline` into your own command if you want it.")
        else:
            print(onboard.render_diff([change], change.path.parent))
            if args.yes:
                onboard.apply_changes([change])
    if args.yes:
        doctor.write_cache(doctor.probe_all(registry))
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    root = _root(args)
    stack = detect.detect_stack(root)
    print(json.dumps({"stack": asdict(stack), "critical_paths": list(detect.detect_critical_paths(root))}, indent=2))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = _root(args)
    answers = onboard.Answers.from_dict(json.loads(Path(args.answers).read_text(encoding="utf-8")))
    changes = onboard.plan_changes(root, answers, core_rules_path().read_text(encoding="utf-8"), __version__)
    if not changes:
        print("no changes")
        return 0
    print(onboard.render_diff(changes, root))
    if args.apply:
        onboard.apply_changes(changes)
        print(f"applied {len(changes)} change(s)")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    prof = load_profile(_root(args))
    if prof is None:
        print("not configured (no .sekure/profile.toml)", file=sys.stderr)
        return 1
    print(json.dumps(asdict(prof), indent=2, default=list))
    return 0


def cmd_budget(args: argparse.Namespace) -> int:
    sample = context.render_session_context(None, skills.load_catalog(paths.skills_dir()), None, True, __version__)
    report = budget.measure(Path(args.agents_md), paths.skills_dir(), paths.agents_dir(), sample)
    print(json.dumps({**asdict(report), "total": report.total}, indent=2))
    problems = report.violations()
    for problem in problems:
        print(f"OVER BUDGET {problem}")
    return 1 if problems else 0


def _set_state(args: argparse.Namespace, **changes: object) -> int:
    root = _root(args)
    state.write_state(root, state.read_state(root).with_changes(**changes))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    hit = matcher.match(args.prompt, matcher.build_index(skills.load_catalog(paths.skills_dir())))
    print(hit.skill if hit else "-")
    return 0


def cmd_statusline(_: argparse.Namespace) -> int:
    return hook_entry.statusline(sys.stdin, sys.stdout)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sekure")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn, help_text: str, root: bool = False) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(fn=fn)
        if root:
            p.add_argument("--root", help="project directory (default: cwd)")
        return p

    add("version", cmd_version, "print version")
    add("doctor", cmd_doctor, "check external tools").add_argument("--json", action="store_true")
    setup = add("setup", cmd_setup, "one-time machine setup")
    setup.add_argument("--yes", action="store_true", help="actually install / write")
    setup.add_argument("--statusline", action="store_true", help="also offer the status line")
    add("detect", cmd_detect, "detect stack and critical paths", root=True)
    init = add("init", cmd_init, "write project files from interview answers", root=True)
    init.add_argument("--answers", required=True, help="JSON file with interview answers")
    init.add_argument("--apply", action="store_true", help="write files (default: diff only)")
    add("profile", cmd_profile, "show effective profile", root=True)
    add("budget", cmd_budget, "check always-on token budget").add_argument("--agents-md", default="AGENTS.md")
    add("off", lambda a: _set_state(a, off=True), "pause warnings and hints", root=True)
    add("on", lambda a: _set_state(a, off=False), "resume", root=True)
    step = add("step", lambda a: _set_state(a, step=a.name), "set current step (status line)", root=True)
    step.add_argument("name")
    add("match", cmd_match, "debug: which skill a prompt routes to").add_argument("prompt")
    add("statusline", cmd_statusline, "status line command (reads Claude Code JSON on stdin)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (ProfileError, onboard.OnboardError, skills.SkillError, OSError, ValueError) as exc:
        print(f"sekure: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_cli.py`
Expected: `9 passed`

- [ ] **Step 5: Full suite with coverage**

Run: `PYTEST --cov=sekure --cov-report=term-missing --cov-fail-under=80`
Expected: all tests pass, coverage ≥80%.

- [ ] **Step 6: Commit**

```bash
git add sekure/cli.py tests/test_cli.py
git commit -m "feat: add sekure CLI"
```

---

### Task 17: `bin/sekure` shim (no second install)

Claude Code puts an enabled plugin's `bin/` folder on the Bash tool's PATH (official plugin security docs). So skills can run `sekure …` with no `uv tool install`. `uv tool install` stays optional for use outside Claude Code.

**Files:**
- Create: `bin/sekure` (executable), `tests/test_bin_shim.py`

- [ ] **Step 1: Write the failing test**

`tests/test_bin_shim.py`:
```python
import os
import subprocess
from pathlib import Path

import sekure

SHIM = Path(__file__).parents[1] / "bin" / "sekure"


def test_shim_is_executable_and_runs_cli():
    assert os.access(SHIM, os.X_OK)
    out = subprocess.run([str(SHIM), "version"], capture_output=True, text=True, timeout=10)
    assert out.returncode == 0 and out.stdout.strip() == sekure.__version__
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `PYTEST tests/test_bin_shim.py`
Expected: FAIL (shim does not exist).

- [ ] **Step 3: Implement**

`bin/sekure`:
```python
#!/usr/bin/env -S python3 -I
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sekure.cli import main  # noqa: E402

raise SystemExit(main())
```
Then run: `chmod +x bin/sekure`

- [ ] **Step 4: Run it and confirm it passes**

Run: `PYTEST tests/test_bin_shim.py`
Expected: `1 passed`

- [ ] **Step 5: Full suite with coverage**

Run: `PYTEST --cov=sekure --cov-report=term-missing --cov-fail-under=80`
Expected: all pass, coverage ≥80%.

- [ ] **Step 6: Commit**

```bash
git add bin/sekure tests/test_bin_shim.py
git commit -m "feat: ship bin/sekure shim on the plugin PATH"
```

---

## Self-review notes
- **Spec coverage (Phase 1a scope):**
  - profiles, presets and invariants (6.6): Task 4
  - dynamic awareness (6.5): Tasks 6, 9, 14
  - onboarding writer (6.7): Tasks 11, 12, 16
  - setup and doctor (6.8): Tasks 8, 15
  - status line and off switch (6.9): Tasks 7, 13, 16
  - speed budgets (6.10): Tasks 6, 14
  - budget check (6.11): Task 10
- **Deferred to Plan 1b:** AGENTS.md / `agents_core.md` content, skills, agents, plugin manifests, CI, routing eval, README, vendored skills, SkillSpector self-scan.
- **Known limitation:** the onboard *interview* is an LLM skill (Plan 1b). This plan provides the deterministic `detect` → `init --answers` (diff) → `init --apply` path the skill drives.
