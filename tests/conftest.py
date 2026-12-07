import os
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


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("network") and os.environ.get("SEKURE_LIVE_NET") != "1":
        pytest.skip("live registry test: set SEKURE_LIVE_NET=1 to run")


@pytest.fixture(autouse=True)
def no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    """Package lookups never reach a real registry from tests. The opener runs in daemon threads, where an
    exception never reaches pytest, so calls are recorded and checked at teardown. Tests marked `network`
    (live, opt-in) or `real_opener` (local HTTP server, real-history scan) keep the real opener."""
    if request.node.get_closest_marker("network") or request.node.get_closest_marker("real_opener"):
        yield []
        return
    calls: list[str] = []

    def refuse(url: str, *_args: object, **_kwargs: object) -> None:
        calls.append(url)
        raise AssertionError("network in tests")

    monkeypatch.setattr("sekure.security.pkg_registry._open", refuse)
    yield calls
    assert not calls, f"network in tests: {calls}"
