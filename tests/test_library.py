import os

import pytest

from sekure import library, paths

REAL_BUNDLED = paths.bundled_library_dir


@pytest.fixture(autouse=True)
def no_bundled(tmp_path_factory, monkeypatch):
    """Tests see only the skills they create, not the plugin's own opt-in library."""
    empty = tmp_path_factory.mktemp("no-bundled")
    monkeypatch.setattr(paths, "bundled_library_dir", lambda: empty)


@pytest.fixture
def lib():
    d = library.library_dir()
    for name in ("strix-a", "strix-b"):
        (d / name).mkdir(parents=True)
        (d / name / "SKILL.md").write_text(name)
    return d


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / ".git" / "info").mkdir(parents=True)
    return root


def test_library_dir_under_sekure_home():
    assert library.library_dir() == paths.sekure_home() / "library" / "skills"


def test_list_library(lib):
    assert library.list_library() == ["strix-a", "strix-b"]


def test_list_library_missing():
    assert library.list_library() == []


def test_enable_links_and_excludes(lib, repo):
    library.enable(repo, "strix-a")
    link = repo / ".claude" / "skills" / "strix-a"
    assert link.is_symlink() and os.readlink(link) == str(lib / "strix-a")
    assert (repo / ".git" / "info" / "exclude").read_text().splitlines().count(".claude/skills/strix-a") == 1


def test_exclude_idempotent_and_preserves(lib, repo):
    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text("# mine")
    library.enable(repo, "strix-a")
    library.disable(repo, "strix-a")
    library.enable(repo, "strix-a")
    lines = exclude.read_text().splitlines()
    assert lines == ["# mine", ".claude/skills/strix-a"]


def test_enable_without_git_dir(lib, tmp_path):
    root = tmp_path / "plain"
    root.mkdir()
    library.enable(root, "strix-a")
    assert (root / ".claude" / "skills" / "strix-a").is_symlink()


@pytest.mark.parametrize("bad", ["../x", "Strix", "a/b", "", "a b"])
def test_enable_bad_name(lib, repo, bad):
    with pytest.raises(library.LibraryError, match="invalid skill name"):
        library.enable(repo, bad)


def test_enable_unknown(lib, repo):
    with pytest.raises(library.LibraryError, match="not in the library"):
        library.enable(repo, "nope")


def test_enable_destination_exists(lib, repo):
    (repo / ".claude" / "skills" / "strix-a").mkdir(parents=True)
    with pytest.raises(library.LibraryError, match="exists"):
        library.enable(repo, "strix-a")


def test_enable_refuses_symlinked_skills_dir(lib, repo, tmp_path):
    (repo / ".claude").mkdir()
    (tmp_path / "evil").mkdir()
    (repo / ".claude" / "skills").symlink_to(tmp_path / "evil")
    with pytest.raises(library.LibraryError, match="symlink"):
        library.enable(repo, "strix-a")
    assert not any((tmp_path / "evil").iterdir())


def test_disable_removes_only_library_link(lib, repo, tmp_path):
    library.enable(repo, "strix-a")
    library.disable(repo, "strix-a")
    assert not (repo / ".claude" / "skills" / "strix-a").is_symlink()
    assert (lib / "strix-a" / "SKILL.md").exists()


def test_disable_refuses_foreign(lib, repo, tmp_path):
    skills = repo / ".claude" / "skills"
    skills.mkdir(parents=True)
    (skills / "real").mkdir()
    (tmp_path / "other").mkdir()
    (skills / "foreign").symlink_to(tmp_path / "other")
    for name in ("real", "foreign", "missing"):
        with pytest.raises(library.LibraryError):
            library.disable(repo, name)
    assert (skills / "foreign").is_symlink() and (skills / "real").is_dir()


def test_disable_bad_name(repo):
    with pytest.raises(library.LibraryError, match="invalid skill name"):
        library.disable(repo, "../x")


def _git(cwd, *args):
    import subprocess

    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True,
    )


def test_enable_in_git_worktree_writes_real_exclude(lib, tmp_path, monkeypatch):
    import shutil

    if shutil.which("git") is None:
        pytest.skip("git unavailable")
    monkeypatch.setenv("HOME", str(tmp_path))
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q")
    _git(main, "commit", "-q", "--allow-empty", "-m", "i")
    wt = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", str(wt))
    assert (wt / ".git").is_file()
    library.enable(wt, "strix-a")
    exclude = main / ".git" / "info" / "exclude"
    assert ".claude/skills/strix-a" in exclude.read_text().splitlines()


def test_enable_git_file_without_git_refuses(lib, tmp_path, monkeypatch):
    import subprocess

    root = tmp_path / "wt2"
    root.mkdir()
    (root / ".git").write_text("gitdir: /nowhere\n")

    def boom(*a, **k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(library.LibraryError, match="git"):
        library.enable(root, "strix-a")
    assert not (root / ".claude" / "skills" / "strix-a").exists()


@pytest.fixture
def bundled(tmp_path, monkeypatch):
    d = tmp_path / "plugin" / "library"
    (d / "ui").mkdir(parents=True)
    (d / "ui" / "SKILL.md").write_text("ui")
    (d / "Bad Name").mkdir()
    monkeypatch.setattr(paths, "bundled_library_dir", lambda: d)
    return d


def test_bundled_library_dir_is_in_the_plugin():
    assert REAL_BUNDLED() == paths.plugin_root() / "library"
    assert (REAL_BUNDLED() / "ui" / "SKILL.md").is_file()


def test_list_includes_bundled(lib, bundled):
    assert library.list_library() == ["strix-a", "strix-b", "ui"]


def test_enable_bundled_goes_through_the_user_library(bundled, repo):
    library.enable(repo, "ui")
    staged = library.library_dir() / "ui"
    assert staged.is_symlink() and os.readlink(staged) == str(bundled / "ui")
    link = repo / ".claude" / "skills" / "ui"
    assert os.readlink(link) == str(staged)
    assert (link / "SKILL.md").read_text() == "ui"
    library.disable(repo, "ui")
    assert not os.path.lexists(link)
    library.enable(repo, "ui")  # the staged link is reused
    assert os.readlink(staged) == str(bundled / "ui")


def test_user_library_copy_wins_over_bundled(lib, bundled, repo):
    (lib / "ui").mkdir()
    (lib / "ui" / "SKILL.md").write_text("mine")
    library.enable(repo, "ui")
    assert (repo / ".claude" / "skills" / "ui" / "SKILL.md").read_text() == "mine"


def test_enable_bundled_refuses_symlinked_library_dir(bundled, repo, tmp_path):
    library.library_dir().parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "elsewhere").mkdir()
    library.library_dir().symlink_to(tmp_path / "elsewhere")
    with pytest.raises(library.LibraryError, match="symlink"):
        library.enable(repo, "ui")
    assert not any((tmp_path / "elsewhere").iterdir())
