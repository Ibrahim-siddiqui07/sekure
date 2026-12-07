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
        f'  triggers: "{triggers}"\n  requires: "{requires}"\n---\n\n# {name}\n\nBody.\n'
    )


@pytest.fixture(autouse=True)
def isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never touch the real ~/.sekure (or ~/.sekure/allow.toml, which follows HOME), and never inherit the
    developer's off switch. HOME gets its own directory, outside any test's tmp_path (used as a project root)."""
    home = tmp_path_factory.mktemp("sekure-home")
    monkeypatch.setenv("SEKURE_HOME", str(home))
    user_home = tmp_path_factory.mktemp("user-home")
    monkeypatch.setenv("HOME", str(user_home))
    # The allow-list trusts only the passwd home; tests stand in a temp account home for it.
    monkeypatch.setattr("sekure.security.allow.account_home", lambda: user_home)
    monkeypatch.delenv("SEKURE_OFF", raising=False)
    return home


@pytest.fixture
def skills_root(tmp_path: Path) -> Path:
    root = tmp_path / "skills"
    for name, (desc, triggers, requires) in SKILLS.items():
        make_skill(root, name, desc, triggers, requires)
    return root
