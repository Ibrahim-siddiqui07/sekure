# Sekure Phase 1b: Content and Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.
> **Deviation from the usual plan format:** these deliverables are mostly prose (rules, skills, agent prompts). Their contract is the test suite in Task 1, written in full here. The content is written straight into the files, so it isn't duplicated in this plan.

**Goal:** Ship everything that turns the Phase 1a runtime into an installable plugin:
- core rules
- 12 skills
- 5 agents
- manifests for Claude Code, Codex and Gemini
- the routing eval
- CI
- docs

**Architecture:**
- **Content contract first.** Every skill, agent and manifest is validated by `tests/test_content.py`: frontmatter keys allowed by the Agent Skills standard, description shape, unique triggers, routing coverage, the always-on token budget, and manifest version sync.
- **Long proven procedures live in `references/`** and load only on demand. These are superpowers' MIT-licensed debugging, verification and TDD guides, adapted and attributed.

**Tech Stack:** Markdown, JSON, GitHub Actions, Python stdlib (eval script).

---

## Task 1: Content contract tests (write first, see them fail)

**Files:** Create `tests/test_content.py`.

```python
import json
import re
from pathlib import Path

import pytest

from sekure import __version__, budget, context, matcher, profile, skills
from sekure.skills import parse_frontmatter

ROOT = Path(__file__).parents[1]
SKILLS_DIR = ROOT / "skills"
AGENTS_DIR = ROOT / "agents"
CORE = ROOT / "sekure" / "templates" / "agents_core.md"
EXPECTED_SKILLS = {"build", "debug", "verify", "review", "security", "slop", "perf",
                   "browser", "research", "panel", "vault", "onboard"}
EXPECTED_AGENTS = {"scout", "panel-critic", "panel-advocate", "panel-independent", "panel-judge"}
# Agent Skills standard keys + documented Claude Code extensions.
ALLOWED_SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools",
                      "when_to_use", "context", "agent", "model", "disable-model-invocation"}
MODEL_ALIASES = {"haiku", "sonnet", "opus", "inherit"}
MAX_SKILL_CHARS = 6000


def catalog():
    return skills.load_catalog(SKILLS_DIR)


def test_expected_skills_present():
    assert {s.name for s in catalog()} == EXPECTED_SKILLS


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS))
def test_skill_contract(name):
    text = (SKILLS_DIR / name / "SKILL.md").read_text()
    meta = parse_frontmatter(text)
    assert set(meta) <= ALLOWED_SKILL_KEYS, set(meta) - ALLOWED_SKILL_KEYS
    desc = meta["description"]
    assert desc.startswith("Use when") and "Not for" in desc and len(desc) <= 400
    assert meta["metadata"]["triggers"].strip()
    assert "\nNext:" in text
    assert len(text) <= MAX_SKILL_CHARS


def test_triggers_unique_across_skills():
    owner: dict[str, str] = {}
    for s in catalog():
        for trigger in s.triggers:
            key = matcher.normalize(trigger).strip()
            assert owner.get(key, s.name) == s.name, f"{trigger!r}: {owner[key]} and {s.name}"
            owner[key] = s.name


def test_skill_reference_links_resolve():
    for md in SKILLS_DIR.glob("*/SKILL.md"):
        for ref in re.findall(r"\]\((references/[^)]+)\)", md.read_text()):
            assert (md.parent / ref).is_file(), f"{md}: missing {ref}"


def test_expected_agents_present():
    assert {p.stem for p in AGENTS_DIR.glob("*.md")} == EXPECTED_AGENTS


@pytest.mark.parametrize("name", sorted(EXPECTED_AGENTS))
def test_agent_contract(name):
    meta = parse_frontmatter((AGENTS_DIR / f"{name}.md").read_text())
    assert meta["name"] == name and meta["description"]
    assert meta["model"] in MODEL_ALIASES and meta["tools"]


def test_panel_seats_cannot_modify_anything():
    for seat in ("panel-critic", "panel-advocate", "panel-independent"):
        tools = str(parse_frontmatter((AGENTS_DIR / f"{seat}.md").read_text())["tools"])
        assert not re.search(r"\b(Edit|Write|Bash|NotebookEdit)\b", tools), seat


def test_judge_runs_on_strongest_model():
    assert parse_frontmatter((AGENTS_DIR / "panel-judge.md").read_text())["model"] == "opus"


def test_forked_skills_point_at_real_agents():
    for s in catalog():
        meta = parse_frontmatter(s.path.read_text())
        if meta.get("context") == "fork":
            assert (AGENTS_DIR / f"{meta['agent']}.md").is_file(), s.name


def test_core_rules_route_every_skill():
    text = CORE.read_text()
    for name in EXPECTED_SKILLS - {"onboard"}:
        assert f"`{name}`" in text, name


def test_always_on_budget_worst_case():
    prof = profile.build_profile({"sekure_version": "0.0.0"})
    sample = context.render_session_context(prof, catalog(), None, True, __version__)
    report = budget.measure(CORE, SKILLS_DIR, AGENTS_DIR, sample)
    assert report.violations() == [], report


def test_manifests_in_sync():
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    codex = json.loads((ROOT / ".codex-plugin" / "plugin.json").read_text())
    gemini = json.loads((ROOT / "gemini-extension.json").read_text())
    entry = market["plugins"][0]
    assert plugin["name"] == entry["name"] == codex["name"] == gemini["name"] == "sekure"
    assert plugin["version"] == entry["version"] == codex["version"] == gemini["version"] == __version__
    assert entry["source"] == "./" and codex["skills"] == "./skills/"


def test_vendored_references_are_attributed():
    notice = (ROOT / "NOTICE.md").read_text()
    for ref in SKILLS_DIR.glob("*/references/*.md"):
        if "Adapted from obra/superpowers" in ref.read_text()[:300]:
            assert "Copyright (c) 2025 Jesse Vincent" in notice
```

- [ ] Run `PYTEST tests/test_content.py` and confirm it FAILS (no skills/agents yet).
- [ ] Commit: `test: add content contract for skills, agents, manifests`

## Task 2: Core rules

**Files:**
- Create `sekure/templates/agents_core.md`. Projects receive this content between the Sekure markers.
- Modify `sekure/cli.py` `cmd_budget` so it measures the worst-case configured sample (default profile, OFF, version mismatch, doctor unchecked) instead of the unconfigured one. Add `test_budget_uses_worst_case_sample` to `tests/test_cli.py`: it asserts the reported `session_start` exceeds the unconfigured sample's tokens.

**Acceptance:**
- ≤100 lines and ≤1,500 tokens.
- Sections: working style, anti-slop, security baseline, critical paths, honesty/anti-sycophancy, routing table naming every skill except `onboard`, efficiency.
- Written from scratch, informed by `docs/research/`.

- [ ] Write, run `PYTEST tests/test_cli.py`, commit `feat: add core engineering rules and worst-case budget sample`.

## Task 3: Vendored references

**Files:** copy from superpowers v5.1.0 (local plugin cache, MIT):
- `skills/systematic-debugging/SKILL.md` → `skills/debug/references/systematic-debugging.md`
- `skills/verification-before-completion/SKILL.md` → `skills/verify/references/verification-before-completion.md`
- `skills/test-driven-development/SKILL.md` → `skills/build/references/test-driven-development.md`

For each file:
1. Strip the frontmatter.
2. Prepend `> Adapted from obra/superpowers v5.1.0 (MIT). See NOTICE.md.`
3. Replace cross-references to `superpowers:*` skills with the matching Sekure skill name, or remove them.

Create `NOTICE.md` with the superpowers copyright line and the full MIT permission notice.

- [ ] Commit `chore: vendor superpowers debugging, verification, TDD references (MIT)`.

## Task 4: Skills (12)

**Files:** `skills/<name>/SKILL.md` for build, debug, verify, review, security, slop, perf, browser, research, panel, vault, onboard.

**Acceptance (beyond the Task 1 tests):**
- **Description shape:** "Use when …. Not for … (use X)."
- **Triggers:** in `metadata.triggers`, as natural phrasings a user would type.
- **Status line:** each body starts with `Run \`sekure step <name>\``, except `research`, which is forked.
- **Content:** short numbered procedure that ends in a `Next:` handoff.
- **Long procedures** go to `references/`.
- **research:** `context: fork`, `agent: scout`, and uses `$ARGUMENTS`.
- **browser:** `metadata.requires: "agent-browser"`.
- **slop:** says Phase 1 is rubric-only and "uncalibrated".
- **perf:** fast-anything only when `perf.fast_anything` is enabled, and only after `panel`.
- **onboard:** drives `sekure detect` → interview → `sekure init --answers` (diff) → `--apply` after approval → `sekure doctor`.

- [ ] Run `PYTEST tests/test_content.py -k skill`, then commit `feat: add skill catalog`.

## Task 5: Agents (5)

**Files:** `agents/scout.md` (haiku; Read, Grep, Glob, WebSearch, WebFetch), `agents/panel-critic.md`, `agents/panel-advocate.md`, `agents/panel-independent.md` (sonnet; Read, Grep, Glob), `agents/panel-judge.md` (opus; Read, Grep, Glob, Bash, with Bash limited to read-only commands and running tests).

**Acceptance:**
- Each agent is defined by its job, the evidence rules it follows and its output format, not by persona flattery.
- Panel seats are told they are blind to each other.
- The judge weighs evidence, not eloquence or majority, and outputs a verdict, a confidence level and the deciding evidence.

- [ ] Run `PYTEST tests/test_content.py -k agent`, then commit `feat: add scout and 4by1 panel agents`.

## Task 6: Manifests

**Files:**
- `.claude-plugin/plugin.json`
- `.claude-plugin/marketplace.json` (marketplace `sekure`, plugin source `./`)
- `.codex-plugin/plugin.json` (`"skills": "./skills/"`)
- `gemini-extension.json` (`contextFileName: "GEMINI.md"`)
- `GEMINI.md`, containing `@sekure/templates/agents_core.md`

All of them use version `0.1.0`.

- [ ] Run `PYTEST tests/test_content.py`, which must be fully green. Commit `feat: add plugin manifests for Claude Code, Codex, Gemini`.

## Task 7: Routing eval

**Files:** `evals/routing.jsonl`, `evals/routing.py`, `tests/test_routing_eval.py`.

- **Dataset:** ≥45 cases `{"prompt": …, "skill": <name>|"none"}` covering every skill with at least 3 natural phrasings, plus ≥8 `none` cases (chit-chat, ambiguous asks).
- **`offline` mode (CI, free):** runs the keyword matcher. Reports precision (of the hints that fired, how many were right) and recall. Exits 1 if precision < 0.95, because a wrong hint is worse than none.
- **`live` mode (manual, costs tokens):** runs `claude -p <prompt> --plugin-dir <repo> --output-format stream-json --verbose --permission-mode plan` and parses the first `Skill` tool_use from the stream. Reports accuracy against the expected skill.

Tests:
```python
import json

from evals import routing


def test_skill_from_stream_finds_first_skill_call():
    lines = [
        "not json",
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}}),
        json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "sekure:debug"}}]}}),
    ]
    assert routing.skill_from_stream(lines) == "debug"
    assert routing.skill_from_stream(["{}"]) == "none"


def test_offline_scores(tmp_path):
    cases = [{"prompt": "fix this bug", "skill": "debug"}, {"prompt": "hello", "skill": "none"},
             {"prompt": "fix this bug", "skill": "build"}]
    index = (("bug", "debug"),)
    result = routing.score_offline(cases, index)
    assert result["fired"] == 2 and result["correct"] == 1 and result["precision"] == 0.5


def test_live_uses_runner():
    cases = [{"prompt": "x", "skill": "debug"}, {"prompt": "y", "skill": "none"}]
    def runner(prompt):
        return [json.dumps({"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "debug"}}]}})] if prompt == "x" else []
    assert routing.score_live(cases, runner)["accuracy"] == 1.0


def test_dataset_offline_meets_precision_bar():
    assert routing.main(["offline"]) == 0
```
`evals/__init__.py` is empty so `from evals import routing` works with `pythonpath = ["."]`.

- [ ] **Spike, one live call:** run `python3 evals/routing.py live --limit 1`. Confirm the stream contains a `Skill` tool_use. If the event shape differs, adapt `skill_from_stream` and its test to the real shape, and record the shape in `docs/research/research-claude-code-facts.md`.
- [ ] Commit `feat: add routing eval (offline matcher + live claude -p)`.

## Task 8: CI

**Files:** `.github/workflows/ci.yml`.
- **Job `test`:** Python 3.11 and 3.13 matrix. `pip install pytest==9.0.2 pytest-cov==<pinned>`, then pytest with `--cov-fail-under=80`, then `python -I bin/sekure budget --agents-md sekure/templates/agents_core.md`, then `python evals/routing.py offline`.
- **Job `skillspector`:** `uvx --python 3.13 --from git+https://github.com/NVIDIA/skillspector.git@v2.13.7 skillspector scan skills/ --no-llm --format sarif --output skillspector.sarif`, uploaded with `github/codeql-action/upload-sarif`.
- **Hardening:** every action is pinned to a full commit SHA (resolve with `gh api repos/<owner>/<action>/commits/<tag> --jq .sha`), `permissions: contents: read` by default, and `security-events: write` only on the SARIF job.

- [ ] Commit `ci: add tests, budget, routing and SkillSpector jobs`.

## Task 9: Docs

**Files:**
- `README.md`: what it is, install (marketplace add, plugin install, first session runs onboarding, optional `sekure setup`), commands, presets, how routing works, research credits.
- `AGENTS.md`: contributor rules for this repo (test command, budget, don't edit vendored references in place).
- `CLAUDE.md`: `@AGENTS.md`.
- Spec patches:
  - 6.3: vendored procedures live in `references/`.
  - 6.11: the routing eval is split into offline (CI) and live (manual).
  - `budget` measures `sekure/templates/agents_core.md`.

- [ ] Run the full suite plus budget plus offline eval, then commit `docs: add README, contributor guide, spec updates`.
