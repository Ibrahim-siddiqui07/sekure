"""pkg_cache: a trusted per-user cache of registry facts with short TTLs; anything doubtful is ignored."""
import json
import os
from pathlib import Path

import pytest

from sekure.security import pkg_cache
from sekure.security.types import Lookup

T0 = 1_800_000_000.0
HOUR = 3600
DAY = 24 * HOUR


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    return root


def cache_file():
    return Path.home() / ".sekure" / "pkgcache.json"


def store(project, results, now=T0):
    pkg_cache.Cache(project, now).put(results)


def fetch(project, key, now=T0):
    return pkg_cache.Cache(project, now).get(key)


def test_roundtrip_and_format(project):
    store(project, {("npm", "left-pad"): Lookup("old", created="2016-03-14T21:10:30.163Z"),
                    ("pypi", "requests"): Lookup("missing")})
    data = json.loads(cache_file().read_text())
    assert data["v"] == 1
    assert data["entries"]["npm:left-pad"] == {"state": "old", "at": T0, "created": "2016-03-14T21:10:30.163Z"}
    assert fetch(project, ("npm", "left-pad")) == Lookup("old", created="2016-03-14T21:10:30.163Z")
    assert fetch(project, ("pypi", "requests")) == Lookup("missing")
    assert fetch(project, ("npm", "other")) is None


def test_errors_are_never_stored(project):
    store(project, {("npm", "x"): Lookup("error", "registry did not answer")})
    assert not cache_file().exists() or "npm:x" not in cache_file().read_text()


@pytest.mark.parametrize("state,fresh,stale", [("old", 6 * DAY, 8 * DAY), ("young", 59 * 60, 61 * 60),
                                               ("missing", 59 * 60, 61 * 60)])
def test_ttl(project, state, fresh, stale):
    store(project, {("npm", "x"): Lookup(state, created="2026-12-01T00:00:00Z" if state == "young" else "")})
    assert fetch(project, ("npm", "x"), T0 + fresh) is not None
    assert fetch(project, ("npm", "x"), T0 + stale) is None


def test_entries_from_the_future_are_dropped(project):
    store(project, {("npm", "x"): Lookup("old")}, now=T0 + DAY)
    assert fetch(project, ("npm", "x"), T0) is None


def test_eviction_keeps_the_newest(project):
    first = {("npm", f"a{i}"): Lookup("old") for i in range(1990)}
    store(project, first, now=T0)
    store(project, {("npm", f"b{i}"): Lookup("old") for i in range(20)}, now=T0 + 10)
    entries = json.loads(cache_file().read_text())["entries"]
    assert len(entries) == pkg_cache.MAX_ENTRIES
    assert all(f"npm:b{i}" in entries for i in range(20))


@pytest.mark.parametrize("text", ["not json", "[]", '{"v": 2, "entries": {}}', '{"v": 1, "entries": []}',
                                  "{" * 100_000])
def test_malformed_file_is_empty(project, text):
    cache_file().parent.mkdir()
    cache_file().write_text(text)
    assert fetch(project, ("npm", "x")) is None
    store(project, {("npm", "x"): Lookup("old")})
    assert fetch(project, ("npm", "x")) == Lookup("old")


@pytest.mark.parametrize("entry", [
    {"state": "error", "at": T0, "created": ""}, {"state": "old", "at": "now", "created": ""},
    {"state": "old", "at": True, "created": ""}, {"state": "young", "at": T0, "created": "garbage"},
    {"state": "old", "at": T0, "created": 7}, {"state": "old", "at": float("nan"), "created": ""}, "old", None,
])
def test_bad_entries_are_dropped_one_by_one(project, entry):
    cache_file().parent.mkdir()
    entries = {"npm:bad": entry, "npm:good": {"state": "old", "at": T0, "created": ""}}
    cache_file().write_text(json.dumps({"v": 1, "entries": entries}))
    assert fetch(project, ("npm", "bad")) is None
    assert fetch(project, ("npm", "good")) == Lookup("old")


def test_oversized_file_is_ignored(project):
    cache_file().parent.mkdir()
    big = {f"npm:p{i}": {"state": "old", "at": T0, "created": ""} for i in range(30_000)}
    cache_file().write_text(json.dumps({"v": 1, "entries": big}))
    assert cache_file().stat().st_size > pkg_cache.MAX_BYTES
    assert fetch(project, ("npm", "p1")) is None


def test_untrusted_when_home_is_not_the_account_home(project, monkeypatch, tmp_path):
    store(project, {("npm", "x"): Lookup("old")})
    monkeypatch.setenv("HOME", str(tmp_path / "elsewhere"))
    (tmp_path / "elsewhere" / ".sekure").mkdir(parents=True)
    assert fetch(project, ("npm", "x")) is None
    store(project, {("npm", "y"): Lookup("old")})
    assert not (tmp_path / "elsewhere" / ".sekure" / "pkgcache.json").exists()


def test_symlinked_cache_dir_is_untrusted(project, tmp_path):
    target = tmp_path / "planted"
    target.mkdir()
    (target / "pkgcache.json").write_text(json.dumps({"v": 1, "entries": {
        "npm:x": {"state": "missing", "at": T0, "created": ""}}}))
    (Path.home() / ".sekure").symlink_to(target)
    assert fetch(project, ("npm", "x")) is None
    store(project, {("npm", "y"): Lookup("old")})
    assert "npm:y" not in (target / "pkgcache.json").read_text()


def test_symlinked_cache_file_is_untrusted(project, tmp_path):
    target = tmp_path / "planted.json"
    target.write_text(json.dumps({"v": 1, "entries": {"npm:x": {"state": "missing", "at": T0, "created": ""}}}))
    (Path.home() / ".sekure").mkdir()
    cache_file().symlink_to(target)
    assert fetch(project, ("npm", "x")) is None
    store(project, {("npm", "y"): Lookup("old")})
    assert "npm:y" not in target.read_text()


def test_cache_inside_the_project_is_untrusted():
    home = Path.home()
    (home / ".git").mkdir()
    store(home, {("npm", "x"): Lookup("old")})
    assert fetch(home, ("npm", "x")) is None
    assert not cache_file().exists()


def test_cache_owned_by_someone_else_is_untrusted(project, monkeypatch):
    store(project, {("npm", "x"): Lookup("old")})
    real = os.getuid()
    monkeypatch.setattr("sekure.security.allow.os.getuid", lambda: real + 1)
    assert fetch(project, ("npm", "x")) is None


def test_write_failure_is_ignored(project):
    directory = Path.home() / ".sekure"
    directory.mkdir()
    directory.chmod(0o500)
    try:
        store(project, {("npm", "x"): Lookup("old")})  # must not raise
    finally:
        directory.chmod(0o700)
    assert not cache_file().exists()


def test_fifo_cache_file_does_not_block(project):
    (Path.home() / ".sekure").mkdir()
    os.mkfifo(cache_file())
    assert fetch(project, ("npm", "x")) is None


# ---------- namespaced by the network path (proxy, CA bundle) ----------

@pytest.mark.parametrize("var", pkg_cache.NETWORK_ENV)
def test_entries_are_namespaced_by_proxy_and_ca_settings(project, var):
    other = {var: "http://127.0.0.1:9"}
    pkg_cache.Cache(project, T0, other).put({("npm", "left-pad"): Lookup("old", created="2016-03-14T21:10:30Z")})
    assert fetch(project, ("npm", "left-pad")) is None  # a project's proxy cannot poison the plain namespace
    assert pkg_cache.Cache(project, T0, other).get(("npm", "left-pad")).state == "old"
    assert pkg_cache.Cache(project, T0, {var: "http://127.0.0.1:10"}).get(("npm", "left-pad")) is None


def test_no_network_settings_means_the_plain_namespace(project):
    pkg_cache.Cache(project, T0, {"PATH": "/bin", "HTTPS_PROXY": ""}).put({("npm", "a"): Lookup("missing")})
    assert "npm:a" in json.loads(cache_file().read_text())["entries"]
    store(project, {("npm", "b"): Lookup("missing")})
    assert fetch(project, ("npm", "b")).state == "missing"


def test_namespaced_key_format(project):
    pkg_cache.Cache(project, T0, {"SSL_CERT_FILE": "/x.pem"}).put({("pypi", "a"): Lookup("missing")})
    (key,) = json.loads(cache_file().read_text())["entries"]
    space, _, rest = key.partition("|")
    assert rest == "pypi:a" and len(space) == 12 and all(c in "0123456789abcdef" for c in space)
