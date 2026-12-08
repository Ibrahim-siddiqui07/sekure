"""Every git call is read-only and runs no repo-configured command (review: fsmonitor ran, --diff rewrote the index)."""
import os
import stat

from sekure.slop import diff, files, gitcmd, scan

from .helpers import commit_all, git, init_repo, install_fake_ruff, write


def _hooked_repo(tmp_path):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "def f(a):\n    return a\n")
    commit_all(root)
    marker = tmp_path / "hook-ran.txt"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/bin/sh\necho ran >> '{marker}'\nexit 1\n")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    git(root, "config", "core.fsmonitor", str(hook))
    write(root, "a.py", "import os\ndef f(a):\n    return a\n")
    return root, marker


def test_argv_carries_the_hardening_flags(tmp_path):
    argv = gitcmd.argv(tmp_path, "status")
    for flag in ("--no-optional-locks", "core.fsmonitor=false", "core.hooksPath=/dev/null", "core.quotePath=false"):
        assert flag in argv
    assert argv[-1] == "status"


def test_fsmonitor_hook_never_runs(tmp_path, monkeypatch):
    root, marker = _hooked_repo(tmp_path)
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    scan.scan(root, [])
    scan.scan(root, [], base="HEAD")
    scan.ratchet(root, [], "HEAD")
    files.discover(root, [])
    assert not marker.exists()


def test_diff_and_ratchet_leave_the_index_alone(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "def f(a):\n    return a\n")
    commit_all(root)
    os.utime(root / "a.py", (946684800, 946684800))  # stat-dirty: a refreshing git would rewrite the index
    write(root, "new.py", "n = 1\n")  # untracked: the snapshot hashes it, into a temp object store only
    index = root / ".git" / "index"

    def state():
        objects = sorted(p.relative_to(root) for p in (root / ".git" / "objects").rglob("*"))
        return index.stat().st_mtime_ns, index.read_bytes(), objects

    before = state()
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    scan.scan(root, [], base="HEAD")
    assert diff.changed_lines(root, "HEAD") == {"new.py": {1}}
    scan.ratchet(root, [], "HEAD")
    assert state() == before


def test_binary_gitattributes_do_not_hide_changes(tmp_path):
    """Review case `textattr`: `*.py -diff` made --diff see nothing."""
    root = init_repo(tmp_path / "repo")
    write(root, ".gitattributes", "*.py -diff\n")
    write(root, "c.py", "def h(c):\n    return c\n")
    commit_all(root)
    write(root, "c.py", "import os\ndef h(c):\n    print(c)\n    return c\n")
    assert diff.changed_lines(root, "HEAD") == {"c.py": {1, 3}}


def test_a_racily_clean_same_size_edit_is_seen(tmp_path):
    """The snapshot copies the index: a fresh mtime on the copy would make git trust stale stat data and miss an
    edit of the same size made in the same second as the index write."""
    root = init_repo(tmp_path / "repo")
    write(root, "b.py", "y = 1\n")
    commit_all(root)
    stamp = 1_700_000_000
    os.utime(root / "b.py", (stamp, stamp))
    git(root, "add", "b.py")  # the index entry now records mtime == stamp
    write(root, "b.py", "y = 2\n")  # same size
    os.utime(root / "b.py", (stamp, stamp))
    os.utime(root / ".git" / "index", (stamp, stamp))  # racy: the entry is as new as the index
    assert diff.changed_files(root, diff.resolve_base(root, "HEAD")) == {"b.py": "b.py"}


def _filtered_repo(tmp_path):
    """A repo whose config names a clean filter for *.py. Set up after the commit: setup's own add would run it."""
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "def f(a):\n    return a\n")
    write(root, "pkg/b.py", "x = 1\n")
    commit_all(root)
    marker = tmp_path / "filter-ran.txt"
    script = tmp_path / "clean.sh"
    script.write_text(f"#!/bin/sh\necho ran >> '{marker}'\ncat\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    git(root, "config", "filter.x.clean", str(script))
    write(root, ".gitattributes", "*.py filter=x\n")
    return root, marker


def test_clean_filters_never_run(tmp_path, monkeypatch):
    root, marker = _filtered_repo(tmp_path)
    write(root, "a.py", "import os\ndef f(a):\n    return a\n")
    write(root, "new.py", "y = 2\n")
    install_fake_ruff(tmp_path / "bin", monkeypatch, [], exit_code=0)
    scan.scan(root, [])
    scan.scan(root, [], base="HEAD")
    result = scan.ratchet(root, [], "HEAD")
    diff.changed_lines(root, "HEAD")
    assert not marker.exists()
    # Whether a filtered file changed can't be known without running its filter: every one is named, none compared.
    assert result.worse == [] and result.skipped == {"a.py": "filtered", "new.py": "filtered", "pkg/b.py": "filtered"}


def test_filtered_files_are_left_out_of_diff(tmp_path):
    root, marker = _filtered_repo(tmp_path)
    write(root, "a.py", "import os\ndef f(a):\n    return a\n")
    assert diff.changed_lines(root, "HEAD") == {}
    assert not marker.exists()


def test_snapshot_works_from_a_subdirectory_root(tmp_path):
    root = init_repo(tmp_path / "repo")
    body = "".join(f"v{i} = {i}\n" for i in range(10))
    write(root, "pkg/a.py", body)
    write(root, "other/c.py", "z = 1\n")
    commit_all(root)
    write(root, "pkg/a.py", body.replace("v3 = 3", "v3 = 33"))
    (root / "pkg" / "a.py").rename(root / "pkg" / "moved.py")
    write(root, "pkg/new.py", "n = 1\n")
    write(root, "other/c.py", "z = 2\n")
    sub = root / "pkg"
    sha = diff.resolve_base(sub, "HEAD")
    assert diff.changed_files(sub, sha) == {"moved.py": "a.py", "new.py": None}
    assert diff.changed_lines(sub, "HEAD") == {"moved.py": {4}, "new.py": {1}}
