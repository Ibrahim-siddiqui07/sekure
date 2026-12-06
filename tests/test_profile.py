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


@pytest.mark.parametrize("field,value", [
    ("preset", 5),
    ("sekure_version", 1),
    ("priorities", "security"),
    ("priorities", [1, 2]),
    ("critical_paths", "src/**"),
    ("critical_paths", [1]),
    ("team", "yes"),
    ("stack", ["python"]),
    ("features", "all"),
    ("features", {"vault": "yes"}),
    ("overrides", ["x"]),
])
def test_build_profile_rejects_wrong_types(field, value):
    with pytest.raises(prof.ProfileError, match=field):
        prof.build_profile({field: value}, BUILTIN)


@pytest.mark.parametrize("name", ["/tmp/evil", "../x", "A", "a b", "a.b", ""])
def test_preset_name_must_be_simple(name):
    with pytest.raises(prof.ProfileError, match="preset"):
        prof.build_profile({"preset": name}, BUILTIN)


@pytest.mark.parametrize("extends", ["../x", "/tmp/evil", 5])
def test_extends_must_be_simple_name(tmp_path, extends):
    write(tmp_path / "mine.toml", {"extends": extends})
    with pytest.raises(prof.ProfileError, match="extends"):
        prof.resolve_preset("mine", [tmp_path])


def test_resolve_preset_rejects_path_name_directly(tmp_path):
    (tmp_path / "evil.toml").write_text("[x]\na = 1\n")
    with pytest.raises(prof.ProfileError, match="preset"):
        prof.resolve_preset(str(tmp_path / "evil"), [tmp_path])
