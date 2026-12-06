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


def test_state_lives_outside_the_repo(tmp_path, isolated_home):
    import hashlib
    repo = tmp_path / "repo"
    repo.mkdir()
    digest = hashlib.sha256(str(repo.resolve()).encode()).hexdigest()[:16]
    assert paths.state_path(repo) == isolated_home / "projects" / f"{digest}.json"
    assert paths.state_path(repo) != paths.state_path(tmp_path)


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


def test_sekure_home_is_not_a_project_marker(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("SEKURE_HOME", str(home / ".sekure"))
    (home / ".sekure").mkdir(parents=True)
    project = home / "code" / "app"
    project.mkdir(parents=True)
    assert paths.find_project_root(project) == project


def test_git_root_bounds_the_search(tmp_path):
    (tmp_path / ".sekure").mkdir()
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert paths.find_project_root(repo / "src") == repo


def test_default_home_dir_never_a_marker_even_with_custom_sekure_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".sekure").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "elsewhere"))
    (tmp_path / ".git").mkdir()  # bound the walk inside the test dir, whatever lies above it
    project = home / "code" / "app"
    project.mkdir(parents=True)
    assert paths.find_project_root(project) == tmp_path  # walked past home/.sekure
