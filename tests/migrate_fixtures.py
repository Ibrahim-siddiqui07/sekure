import json
from pathlib import Path

CFG = {
    "disable_plugins": ["everything-claude-code", "python-development"],
    "archive_rules_dir": "rules",
    "library_skills": ["strix-a", "strix-b"],
}


def make_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    claude = home / ".claude"
    claude.mkdir(parents=True)
    settings = {
        "enabledPlugins": {
            "everything-claude-code@ecc": True,
            "python-development@wf": True,
            "already-off@wf": False,
            "superpowers@x": True,
        },
        "other": {"keep": 1},
    }
    (claude / "settings.json").write_text(json.dumps(settings, indent=4) + "\n")
    (claude / "rules" / "common").mkdir(parents=True)
    (claude / "rules" / "common" / "a.md").write_text("x" * 40)
    (claude / "rules" / "b.md").write_text("y" * 10)
    shared = home / ".agents" / "skills" / "strix-a"
    shared.mkdir(parents=True)
    (shared / "SKILL.md").write_text("a")
    skills = claude / "skills"
    skills.mkdir()
    (skills / "strix-a").symlink_to(shared)
    shared_b = home / ".agents" / "skills" / "strix-b"
    shared_b.mkdir(parents=True)
    (shared_b / "SKILL.md").write_text("b")
    (skills / "strix-b").symlink_to("../../.agents/skills/strix-b")  # relative, like the real ones
    (skills / "graphify").mkdir()
    for n in ("s1", "s2", "s3"):
        d = claude / "plugins" / "cache" / "mkt" / "everything-claude-code" / "1.0" / "skills" / n
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(n)
    return home


def snapshot(root: Path) -> dict:
    """Every entry under `root` with its type, content and permission bits."""
    out = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            out[rel] = ("link", str(p.readlink()))
        elif p.is_file():
            out[rel] = ("file", p.read_bytes(), p.stat().st_mode & 0o777)
        else:
            out[rel] = ("dir", p.stat().st_mode & 0o777)
    return out


def library_snapshot() -> dict:
    """The SEKURE_HOME library side: files and links only (empty parent dirs may remain)."""
    from sekure import paths

    root = paths.sekure_home() / "library"
    if not root.is_dir():
        return {}
    return {k: v for k, v in snapshot(root).items() if v[0] != "dir"}
