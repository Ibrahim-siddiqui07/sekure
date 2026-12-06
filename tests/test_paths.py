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
