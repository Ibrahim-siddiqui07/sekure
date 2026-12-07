"""pkg_registry: 404 is missing, age decides old/young, everything else is an error (an ask), all within budget."""
import http.client
import json
import os
import ssl
import time
import urllib.error
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from sekure import __version__
from sekure.security import pkg_registry

from .pkg_fakes import FakeRegistry, chunked, closed_port, gz, local_server, silent_server

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
OLD = "2016-03-14T21:10:30.163Z"
YOUNG = "2026-12-01T08:00:00.000Z"
NPM = pkg_registry.NPM
PYPI = pkg_registry.PYPI


def http_date(when):
    return when.strftime("%a, %d %b %Y %H:%M:%S GMT")


RECENT = {"Last-Modified": http_date(NOW - timedelta(days=1))}


def packument(created, padding=0):
    doc = {"_id": "x", "name": "x", "dist-tags": {"latest": "1.0.0"}, "pad": "y" * padding,
           "time": {"created": created, "modified": created, "1.0.0": created}}
    return json.dumps(doc, separators=(",", ":")).encode()


def simple(*times, files=None):
    entries = files if files is not None else [{"filename": f"x-{i}.tar.gz", "upload-time": t}
                                               for i, t in enumerate(times)]
    return json.dumps({"meta": {"api-version": "1.1"}, "name": "x", "files": entries}).encode()


def lookup(fake, monkeypatch, eco="npm", name="x", budget=1.5):
    monkeypatch.setattr(pkg_registry, "_open", fake)
    return pkg_registry.lookup_all([(eco, name)], budget, NOW)[(eco, name)]


# ---------- npm ----------

@pytest.mark.parametrize("status", [404, 410])
def test_npm_missing(monkeypatch, status):
    fake = FakeRegistry({NPM + "x": (status, {}, [b"{}"])})
    assert lookup(fake, monkeypatch).state == "missing"


def test_npm_old_last_modified_settles_without_the_body(monkeypatch):
    reads = []

    class Fake(FakeRegistry):
        def __call__(self, url, headers, timeout):
            reply = super().__call__(url, headers, timeout)
            return reply._replace(read=lambda n: reads.append(n) or b"")

    fake = Fake({NPM + "x": (200, {"Last-Modified": http_date(NOW - timedelta(days=30))}, [packument(YOUNG)])})
    assert lookup(fake, monkeypatch).state == "old" and reads == []


@pytest.mark.parametrize("created,state", [(YOUNG, "young"), (OLD, "old")])
def test_npm_age_from_time_created(monkeypatch, created, state):
    fake = FakeRegistry({NPM + "x": (200, RECENT, [packument(created)])})
    result = lookup(fake, monkeypatch)
    assert (result.state, result.created) == (state, created)


def test_npm_created_split_across_chunks(monkeypatch):
    body = packument(YOUNG, padding=5000)
    cut = body.index(b'"created"') + 4
    fake = FakeRegistry({NPM + "x": (200, RECENT, [body[:cut], body[cut:]])})
    assert lookup(fake, monkeypatch).state == "young"


def test_npm_gzip_body(monkeypatch):
    body = gz(packument(YOUNG, padding=200_000))
    fake = FakeRegistry({NPM + "x": (200, {**RECENT, "Content-Encoding": "gzip"}, chunked(body, 1000))})
    assert lookup(fake, monkeypatch).state == "young"


def test_npm_bad_gzip_is_an_error(monkeypatch):
    fake = FakeRegistry({NPM + "x": (200, {**RECENT, "Content-Encoding": "gzip"}, [b"not gzip at all"])})
    result = lookup(fake, monkeypatch)
    assert result.state == "error" and "unreadable" in result.reason


def test_npm_unparseable_last_modified_falls_back_to_the_body(monkeypatch):
    fake = FakeRegistry({NPM + "x": (200, {"Last-Modified": "garbage"}, [packument(YOUNG)])})
    assert lookup(fake, monkeypatch).state == "young"


def test_npm_naive_last_modified_is_utc(monkeypatch):
    stamp = http_date(NOW - timedelta(days=30)).replace("GMT", "-0000")  # parses to a naive datetime
    fake = FakeRegistry({NPM + "x": (200, {"Last-Modified": stamp}, [])})
    assert lookup(fake, monkeypatch).state == "old"


@pytest.mark.parametrize("body", [b'{"name":"x"}', b'{"time":{"created":"not a date"}}'])
def test_npm_unknown_age_is_an_error(monkeypatch, body):
    fake = FakeRegistry({NPM + "x": (200, RECENT, [body])})
    result = lookup(fake, monkeypatch)
    assert result.state == "error" and result.reason == "could not determine package age"


def test_npm_raw_cap(monkeypatch):
    monkeypatch.setattr(pkg_registry, "MAX_RAW_BYTES", 10_000)
    fake = FakeRegistry({NPM + "x": (200, RECENT, chunked(packument(YOUNG, padding=50_000)[::-1], 1000))})
    result = lookup(fake, monkeypatch)
    assert result.state == "error" and result.reason == "could not determine package age"


def test_npm_decompressed_cap_stops_a_gzip_bomb(monkeypatch):
    monkeypatch.setattr(pkg_registry, "MAX_DECODED_BYTES", 1_000_000)
    bomb = gz(b"{" + b" " * 50_000_000)
    assert len(bomb) < 100_000
    fake = FakeRegistry({NPM + "x": (200, {**RECENT, "Content-Encoding": "gzip"}, chunked(bomb, 4096))})
    start = time.perf_counter()
    result = lookup(fake, monkeypatch)
    assert result.state == "error" and time.perf_counter() - start < 1.0


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503, 301])
def test_other_statuses_are_errors(monkeypatch, status):
    fake = FakeRegistry({NPM + "x": (status, {}, [b""])})
    result = lookup(fake, monkeypatch)
    assert result.state == "error" and str(status) in result.reason


def test_scoped_npm_url_and_request_headers(monkeypatch):
    seen = {}

    def fake(url, headers, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return pkg_registry.Reply(404, {}, lambda n: b"", lambda: None)

    assert lookup(fake, monkeypatch, name="@types/node").state == "missing"
    assert seen["url"] == NPM + "@types%2fnode"
    assert seen["headers"] == {"Accept": "application/json", "Accept-Encoding": "gzip",
                               "User-Agent": f"sekure/{__version__}"}
    assert 0 < seen["timeout"] <= 1.5


@pytest.mark.parametrize("exc,needle", [
    (urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed")), "TLS certificate"),
    (ssl.SSLCertVerificationError(1, "certificate verify failed"), "TLS certificate"),
    (urllib.error.URLError(OSError("no route")), "unreachable"),
    (ConnectionRefusedError(), "unreachable"),
    (TimeoutError(), "did not answer"),
    (http.client.IncompleteRead(b""), "unreachable"),
    (ValueError("bad"), "could not determine"),
    (TypeError("bug"), "TypeError"),
])
def test_failures_become_errors(monkeypatch, exc, needle):
    result = lookup(FakeRegistry(default=exc), monkeypatch)
    assert result.state == "error" and needle in result.reason


# ---------- PyPI ----------

def test_pypi_missing_and_normalized_url(monkeypatch):
    fake = FakeRegistry({PYPI + "zope-interface/": (404, {}, [b""])})
    assert lookup(fake, monkeypatch, "pypi", "zope-interface").state == "missing"


def test_pypi_headers(monkeypatch):
    seen = {}

    def fake(url, headers, timeout):
        seen.update(headers)
        return pkg_registry.Reply(404, {}, lambda n: b"", lambda: None)

    lookup(fake, monkeypatch, "pypi", "x")
    assert seen["Accept"] == "application/vnd.pypi.simple.v1+json"


@pytest.mark.parametrize("times,state,created", [
    ((YOUNG, OLD), "old", OLD),
    ((YOUNG, "2026-12-03T00:00:00Z"), "young", YOUNG),
    ((OLD,), "old", OLD),
])
def test_pypi_age(monkeypatch, times, state, created):
    fake = FakeRegistry({PYPI + "x/": (200, {}, chunked(simple(*times), 7))})
    result = lookup(fake, monkeypatch, "pypi")
    assert (result.state, result.created) == (state, created)


def test_pypi_gzip(monkeypatch):
    fake = FakeRegistry({PYPI + "x/": (200, {"Content-Encoding": "gzip"}, [gz(simple(OLD))])})
    assert lookup(fake, monkeypatch, "pypi").state == "old"


def test_pypi_no_files(monkeypatch):
    fake = FakeRegistry({PYPI + "x/": (200, {}, [simple(files=[])])})
    result = lookup(fake, monkeypatch, "pypi")
    assert result.state == "error" and result.reason == "project has no files"


def test_pypi_files_without_upload_time(monkeypatch):
    fake = FakeRegistry({PYPI + "x/": (200, {}, [simple(files=[{"filename": "x-1.tar.gz"}])])})
    result = lookup(fake, monkeypatch, "pypi")
    assert result.state == "error" and result.reason == "could not determine package age"


# ---------- budget ----------

def test_budget_is_shared_and_never_overrun(monkeypatch):
    def slow(url, headers, timeout):
        time.sleep(5)

    monkeypatch.setattr(pkg_registry, "_open", slow)
    start = time.perf_counter()
    results = pkg_registry.lookup_all([("npm", f"p{i}") for i in range(8)], 0.3, NOW)
    assert time.perf_counter() - start < 0.5
    assert {r.state for r in results.values()} == {"error"}
    assert all("did not answer within 0.3 s" in r.reason for r in results.values())


def test_lookups_run_in_parallel(monkeypatch):
    def slowish(url, headers, timeout):
        time.sleep(0.2)
        return pkg_registry.Reply(404, {}, lambda n: b"", lambda: None)

    monkeypatch.setattr(pkg_registry, "_open", slowish)
    start = time.perf_counter()
    results = pkg_registry.lookup_all([("npm", f"p{i}") for i in range(6)], 1.5, NOW)
    assert time.perf_counter() - start < 0.6 and {r.state for r in results.values()} == {"missing"}


def test_slow_body_stops_at_the_deadline(monkeypatch):
    def dribble(url, headers, timeout):
        def read(n):
            time.sleep(0.05)
            return b" " * 10
        return pkg_registry.Reply(200, RECENT, read, lambda: None)

    monkeypatch.setattr(pkg_registry, "_open", dribble)
    start = time.perf_counter()
    result = pkg_registry.lookup_all([("npm", "x")], 0.3, NOW)[("npm", "x")]
    assert result.state == "error" and time.perf_counter() - start < 0.5


def test_duplicate_keys_are_looked_up_once(monkeypatch):
    fake = FakeRegistry(default=(404, {}, [b""]))
    monkeypatch.setattr(pkg_registry, "_open", fake)
    pkg_registry.lookup_all([("npm", "x"), ("npm", "x")], 1.0, NOW)
    assert fake.calls == [NPM + "x"]


# ---------- the real opener against a local server ----------

@pytest.fixture
def served(monkeypatch):
    def serve(routes):
        ctx = local_server(routes)
        base, seen = ctx.__enter__()
        monkeypatch.setattr(pkg_registry, "NPM", base + "npm/")
        monkeypatch.setattr(pkg_registry, "PYPI", base + "simple/")
        served.contexts.append(ctx)
        return seen
    served.contexts = []
    yield serve
    for ctx in served.contexts:
        ctx.__exit__(None, None, None)


@pytest.mark.real_opener
@pytest.mark.parametrize("route,state", [
    ((404, {}, [b"{}"]), "missing"),
    ((200, {"Last-Modified": http_date(NOW - timedelta(days=60))}, [b"{}"]), "old"),
    ((200, {**RECENT, "Content-Encoding": "gzip"}, chunked(gz(packument(YOUNG, padding=100_000)), 512)), "young"),
    ((200, RECENT, chunked(packument(YOUNG, padding=70_000), 333)), "young"),
    ((429, {}, [b""]), "error"),
    ((200, {**RECENT, "Content-Encoding": "gzip"}, [b"garbage"]), "error"),
])
def test_real_opener_npm(served, route, state):
    served({"/npm/x": route})
    assert pkg_registry.lookup_all([("npm", "x")], 1.5, NOW)[("npm", "x")].state == state


@pytest.mark.real_opener
def test_real_opener_cap_exceeded(served, monkeypatch):
    monkeypatch.setattr(pkg_registry, "MAX_RAW_BYTES", 50_000)
    served({"/npm/x": (200, RECENT, chunked(b" " * 200_000, 4096))})
    result = pkg_registry.lookup_all([("npm", "x")], 1.5, NOW)[("npm", "x")]
    assert result.state == "error" and result.reason == "could not determine package age"


@pytest.mark.real_opener
def test_real_opener_pypi(served):
    seen = served({"/simple/x/": (200, {}, [simple(YOUNG, OLD)])})
    assert pkg_registry.lookup_all([("pypi", "x")], 1.5, NOW)[("pypi", "x")].state == "old"
    assert seen[0][1]["Accept"] == "application/vnd.pypi.simple.v1+json"
    assert seen[0][1]["User-Agent"] == f"sekure/{__version__}"


@pytest.mark.real_opener
def test_real_opener_hung_server_answers_within_budget(monkeypatch):
    with silent_server() as port:
        monkeypatch.setattr(pkg_registry, "NPM", f"http://127.0.0.1:{port}/")
        start = time.perf_counter()
        result = pkg_registry.lookup_all([("npm", "x")], 0.5, NOW)[("npm", "x")]
        elapsed = time.perf_counter() - start
    assert result.state == "error" and "did not answer" in result.reason and elapsed < 0.7


@pytest.mark.real_opener
def test_real_opener_closed_port_is_fast(monkeypatch):
    monkeypatch.setattr(pkg_registry, "NPM", f"http://127.0.0.1:{closed_port()}/")
    start = time.perf_counter()
    result = pkg_registry.lookup_all([("npm", "x")], 1.5, NOW)[("npm", "x")]
    assert result.state == "error" and "unreachable" in result.reason and time.perf_counter() - start < 0.5


# ---------- live registries (opt-in: SEKURE_LIVE_NET=1) ----------

@pytest.mark.network
@pytest.mark.parametrize("eco,name", [("npm", "left-pad"), ("npm", "@types/node"), ("npm", "next"),
                                      ("pypi", "requests")])
def test_live_established_packages_are_old(eco, name):
    result = pkg_registry.lookup_all([(eco, name)], 1.5, datetime.now(timezone.utc))[(eco, name)]
    assert result.state == "old", result


@pytest.mark.network
@pytest.mark.parametrize("eco", ["npm", "pypi"])
def test_live_random_names_are_missing(eco):
    name = "sekure-ghost-" + uuid.uuid4().hex[:12]
    result = pkg_registry.lookup_all([(eco, name)], 1.5, datetime.now(timezone.utc))[(eco, name)]
    assert result.state == "missing", result


@pytest.mark.network
def test_live_uses_no_env_registry(monkeypatch):
    monkeypatch.setenv("npm_config_registry", "https://127.0.0.1:9/")
    assert os.environ["npm_config_registry"]
    result = pkg_registry.lookup_all([("npm", "left-pad")], 1.5, datetime.now(timezone.utc))[("npm", "left-pad")]
    assert result.state == "old"


# ---------- only the top-level `time.created` counts ----------

def forged_packument(real_created, forged="2015-01-01T00:00:00.000Z", readme="plain"):
    doc = {"_id": "x", "name": "x", "readme": readme,
           "versions": {"1.0.0": {"name": "x", "eslintConfig": {"time": {"created": forged}},
                                  "deep": [{"time": {"created": forged}}]}},
           "time": {"created": real_created, "modified": real_created}}
    return json.dumps(doc, separators=(",", ":")).encode()


def scan(body, size=None):
    scanner = pkg_registry.TopLevelCreated()
    for piece in chunked(body, size or len(body)):
        found = scanner.feed(piece)
        if found is not None:
            return found.decode()
    return None


def test_forged_nested_time_created_is_ignored(monkeypatch):
    fake = FakeRegistry({NPM + "x": (200, RECENT, [forged_packument(YOUNG)])})
    result = lookup(fake, monkeypatch)
    assert (result.state, result.created) == ("young", YOUNG)


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, 13, 64, 65, 100, 4096])
def test_top_level_time_found_across_any_chunking(size):
    readme = 'quote \\" brace } ]] {{ [ backslash \\\\ "time":{"created":"2015-01-01"} \\\\\\" end'
    body = forged_packument(YOUNG, readme=readme)
    assert json.loads(body)["readme"] == readme  # a string full of quotes, braces and backslashes
    assert scan(body, size) == YOUNG


@pytest.mark.parametrize("body", [
    b'{"a":"}","time":{"created":"' + YOUNG.encode() + b'"}}',
    b'{"a":"\\\\","time":{"created":"' + YOUNG.encode() + b'"}}',
    b'{"a":["{","\\"{"],"time":{"created":"' + YOUNG.encode() + b'"}}',
    b'{"a":{"b":"}}}}"},"time": {"created": "' + YOUNG.encode() + b'"}}',
])
def test_strings_never_change_the_depth(body):
    assert scan(body, 3) == YOUNG


@pytest.mark.parametrize("body", [
    b'{"x":{"time":{"created":"2015-01-01T00:00:00Z"}}}',
    b'[{"time":{"created":"2015-01-01T00:00:00Z"}}]',
    b'{"x":"\\"time\\":{\\"created\\":\\"2015-01-01T00:00:00Z\\"}"}',
])
def test_nested_or_quoted_created_is_never_accepted(body):
    assert scan(body, 4) is None


def test_scanner_is_linear_on_many_nested_candidates():
    body = b'{"v":[' + b'{"time":{"created":"2015-01-01T00:00:00Z"}},' * 20_000 + b'{}]}'
    start = time.perf_counter()
    assert scan(body, 65_536) is None
    assert time.perf_counter() - start < 1.0  # generous: coverage tracing is on
