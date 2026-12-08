import os

import pytest

from sekure import fsutil


def test_writes_new_file_creating_parents(tmp_path):
    fsutil.safe_write(tmp_path / "a" / "b.txt", "hi", tmp_path)
    assert (tmp_path / "a" / "b.txt").read_text() == "hi"
    assert not [p for p in (tmp_path / "a").iterdir() if p.suffix == ".tmp"]


def test_overwrites_existing_regular_file(tmp_path):
    (tmp_path / "f").write_text("old")
    fsutil.safe_write(tmp_path / "f", "new", tmp_path)
    assert (tmp_path / "f").read_text() == "new"


def test_refuses_symlink_file(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("secret")
    root = tmp_path / "root"
    root.mkdir()
    (root / "f").symlink_to(victim)
    with pytest.raises(fsutil.UnsafePathError):
        fsutil.safe_write(root / "f", "pwn", root)
    assert victim.read_text() == "secret"


def test_refuses_dangling_symlink_file(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "f").symlink_to(tmp_path / "nowhere")
    with pytest.raises(fsutil.UnsafePathError):
        fsutil.safe_write(root / "f", "pwn", root)
    assert not (tmp_path / "nowhere").exists()


def test_refuses_symlinked_parent_dir(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    (root / ".claude").symlink_to(elsewhere)
    with pytest.raises(fsutil.UnsafePathError):
        fsutil.safe_write(root / ".claude" / "settings.json", "pwn", root)
    assert list(elsewhere.iterdir()) == []


def test_refuses_path_outside_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    for bad in (tmp_path / "other.txt", root / ".." / "other.txt"):
        with pytest.raises(fsutil.UnsafePathError):
            fsutil.safe_write(bad, "pwn", root)
    assert not (tmp_path / "other.txt").exists()


def test_symlinked_root_itself_is_allowed(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    fsutil.safe_write(link / "f.txt", "ok", link)
    assert (real / "f.txt").read_text() == "ok"


def test_temp_file_cleaned_on_error(tmp_path, monkeypatch):
    def boom(src, dst):
        raise OSError("nope")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        fsutil.safe_write(tmp_path / "f", "x", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_unsafe_path_error_is_value_error():
    assert issubclass(fsutil.UnsafePathError, ValueError)


def test_overwrite_preserves_mode(tmp_path):
    target = tmp_path / "f"
    target.write_text("old")
    target.chmod(0o644)
    fsutil.safe_write(target, "new", tmp_path)
    assert target.read_text() == "new"
    assert (target.stat().st_mode & 0o777) == 0o644


def test_new_file_mode_unchanged_behaviour(tmp_path):
    fsutil.safe_write(tmp_path / "n", "x", tmp_path)
    assert (tmp_path / "n").read_text() == "x"


def test_safe_write_accepts_bytes_and_keeps_the_same_guards(tmp_path):
    fsutil.safe_write(tmp_path / "fonts" / "a.woff2", b"wOF2\x00\x01", tmp_path)
    assert (tmp_path / "fonts" / "a.woff2").read_bytes() == b"wOF2\x00\x01"
    outside = tmp_path.parent / "elsewhere.bin"
    import pytest as _pytest
    with _pytest.raises(fsutil.UnsafePathError):
        fsutil.safe_write(outside, b"x", tmp_path)
