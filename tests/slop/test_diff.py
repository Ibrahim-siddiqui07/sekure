import pytest

from sekure.slop import diff

from .helpers import commit_all, git, init_repo, write


@pytest.fixture
def repo(tmp_path):
    root = init_repo(tmp_path / "repo")
    write(root, "a.py", "one = 1\ntwo = 2\nthree = 3\n")
    write(root, "gone.py", "x = 1\n")
    write(root, "old_name.py", "keep = 1\n")
    commit_all(root)
    return root


def test_modified_lines_only(repo):
    write(repo, "a.py", "one = 1\nTWO = 2\nthree = 3\nfour = 4\n")
    assert diff.changed_lines(repo, "HEAD") == {"a.py": {2, 4}}


def test_untracked_file_is_fully_changed_and_deleted_file_ignored(repo):
    write(repo, "new.py", "n = 1\nm = 2\n")
    (repo / "gone.py").unlink()
    assert diff.changed_lines(repo, "HEAD") == {"new.py": {1, 2}}


def test_staged_new_file_counts_all_lines(repo):
    write(repo, "staged.py", "a = 1\nb = 2\n")
    git(repo, "add", "staged.py")
    assert diff.changed_lines(repo, "HEAD") == {"staged.py": {1, 2}}


def test_pure_rename_has_no_changed_lines(repo):
    git(repo, "mv", "old_name.py", "new_name.py")
    assert diff.changed_lines(repo, "HEAD").get("new_name.py", set()) == set()


def test_committed_changes_since_base_count(repo):
    base = git(repo, "rev-parse", "HEAD").strip()
    write(repo, "a.py", "one = 1\ntwo = 2\nthree = 3\nfour = 4\n")
    commit_all(repo)
    assert diff.changed_lines(repo, base) == {"a.py": {4}}


def test_added_line_that_looks_like_a_header_is_content(repo):
    write(repo, "a.py", "one = 1\ntwo = 2\nthree = 3\n++ b/evil.py\n")
    assert diff.changed_lines(repo, "HEAD") == {"a.py": {4}}


def test_quoted_paths_are_unquoted(repo):
    write(repo, 'we"ird.py', "x = 1\n")
    git(repo, "add", "-A")
    assert diff.changed_lines(repo, "HEAD") == {'we"ird.py': {1}}


@pytest.mark.parametrize("quoted,plain", [
    ('"b/we\\"ird.py"', 'b/we"ird.py'), ('"b/tab\\there.py"', "b/tab\there.py"),
    ('"b/caf\\303\\251.py"', "b/café.py"), ("b/plain.py", "b/plain.py"), ('"b/back\\\\slash.py"', "b/back\\slash.py"),
])
def test_unquote(quoted, plain):
    assert diff.unquote(quoted) == plain


def test_parse_handles_deletion_only_hunks_and_no_newline_markers():
    text = (
        "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -3,2 +2,0 @@\n-gone\n-gone\n"
        "@@ -9 +9 @@\n-old\n+new\n\\ No newline at end of file\n"
        "diff --git a/d.py b/d.py\ndeleted file mode 100644\n--- a/d.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
    )
    assert diff.parse_unified(text) == {"x.py": {9}}


@pytest.mark.parametrize("base", ["-x", "--output=/tmp/pwned", "nope-not-a-ref", "HEAD~99", ""])
def test_invalid_base_is_a_clean_usage_error(repo, base):
    with pytest.raises(diff.DiffError):
        diff.changed_lines(repo, base)
    assert not (repo.parent / "pwned").exists()


def test_not_a_git_repo_is_a_usage_error(tmp_path):
    with pytest.raises(diff.DiffError, match="git"):
        diff.changed_lines(tmp_path, "HEAD")
