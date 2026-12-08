import json
import re
from pathlib import Path

import pytest

from sekure import __version__, budget, context, matcher, profile, skills
from sekure.skills import parse_frontmatter

ROOT = Path(__file__).parents[1]
SKILLS_DIR = ROOT / "skills"
LIBRARY_DIR = ROOT / "library"
AGENTS_DIR = ROOT / "agents"
CORE = ROOT / "sekure" / "templates" / "agents_core.md"
EXPECTED_SKILLS = {"build", "debug", "verify", "review", "security", "slop", "perf", "plan",
                   "browser", "research", "panel", "vault", "onboard"}
EXPECTED_LIBRARY = {"ui"}  # opt-in: shipped with the plugin, loaded only where `sekure skills enable` links them
EXPECTED_AGENTS = {"scout", "panel-critic", "panel-advocate", "panel-independent", "panel-judge"}
# Agent Skills standard keys + documented Claude Code extensions.
ALLOWED_SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools",
                      "when_to_use", "context", "agent", "model", "disable-model-invocation"}
MODEL_ALIASES = {"haiku", "sonnet", "opus", "inherit"}
MAX_SKILL_CHARS = 6000


def catalog():
    return skills.load_catalog(SKILLS_DIR)


def library_catalog():
    return skills.load_catalog(LIBRARY_DIR)


def test_expected_skills_present():
    assert {s.name for s in catalog()} == EXPECTED_SKILLS


def test_expected_library_skills_present():
    assert {s.name for s in library_catalog()} == EXPECTED_LIBRARY


def _skill_md(name):
    return (SKILLS_DIR if name in EXPECTED_SKILLS else LIBRARY_DIR) / name / "SKILL.md"


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILLS | EXPECTED_LIBRARY))
def test_skill_contract(name):
    text = _skill_md(name).read_text()
    meta = parse_frontmatter(text)
    assert set(meta) <= ALLOWED_SKILL_KEYS, set(meta) - ALLOWED_SKILL_KEYS
    desc = meta["description"]
    assert desc.startswith("Use when") and "Not for" in desc and len(desc) <= 400
    assert meta["metadata"]["triggers"].strip()
    assert "\nNext:" in text
    assert len(text) <= MAX_SKILL_CHARS


def test_triggers_unique_across_skills():
    owner: dict[str, str] = {}
    for s in catalog() + library_catalog():
        for trigger in s.triggers:
            key = matcher.normalize(trigger).strip()
            assert owner.get(key, s.name) == s.name, f"{trigger!r}: {owner[key]} and {s.name}"
            owner[key] = s.name


def test_skill_reference_links_resolve():
    for md in [*SKILLS_DIR.glob("*/SKILL.md"), *LIBRARY_DIR.glob("*/SKILL.md")]:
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


def test_core_rules_port_immutability_and_no_hardcoded_config():
    text = CORE.read_text(encoding="utf-8")
    assert "- Prefer immutable data: return new values instead of mutating inputs." in text
    assert "- No magic numbers or hardcoded config; use named constants or configuration." in text


# Single generic words fire on unrelated requests ("rename usr in auth.py" -> security).
# Held-out eval 2026-12-06: these caused 3 of 8 hints to be wrong. Triggers must be specific.
AMBIGUOUS_SINGLE_WORDS = {"build", "auth", "error", "compare", "test", "fix", "add", "check",
                          "make", "update", "code", "change", "run", "help"}


def test_no_ambiguous_single_word_triggers():
    for s in catalog() + library_catalog():
        bad = [t for t in s.triggers if matcher.normalize(t).strip() in AMBIGUOUS_SINGLE_WORDS]
        assert not bad, f"{s.name}: ambiguous triggers {bad}"


def test_library_skills_stay_out_of_the_always_on_catalog():
    assert not EXPECTED_LIBRARY & {s.name for s in catalog()}
    assert all(s.path.is_relative_to(LIBRARY_DIR) for s in library_catalog())


def test_ui_skill_avoids_browser_triggers():
    ui = {matcher.normalize(t).strip() for t in skills.load_skill(LIBRARY_DIR / "ui" / "SKILL.md").triggers}
    assert not ui & {"check the ui", "screenshot", "test the page"}
