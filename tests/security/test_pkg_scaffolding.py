"""The test harness itself: no test reaches a real registry, and the fakes behave like the real opener."""
import urllib.request

import pytest

from sekure.security import pkg_registry

from .pkg_fakes import FakeRegistry, chunked, closed_port, local_server


def test_real_opener_is_replaced_in_tests(no_network):
    with pytest.raises(AssertionError, match="network in tests"):
        pkg_registry._open("https://registry.npmjs.org/left-pad", {}, 1.0)
    assert no_network == ["https://registry.npmjs.org/left-pad"]
    no_network.clear()  # the fixture would otherwise fail this test at teardown


def test_fake_registry_serves_chunks_and_records_calls():
    fake = FakeRegistry({"u": (200, {"Last-Modified": "x"}, [b"ab", b"c"])})
    reply = fake("u", {}, 1.0)
    assert reply.status == 200 and reply.headers == {"last-modified": "x"}
    assert [reply.read(10), reply.read(10), reply.read(10)] == [b"ab", b"c", b""]
    assert fake.calls == ["u"]


def test_fake_registry_raises_configured_errors():
    with pytest.raises(OSError):
        FakeRegistry(default=OSError("down"))("u", {}, 1.0)


@pytest.mark.real_opener
def test_local_server_through_the_real_opener():
    with local_server({"/x": (200, {"X-A": "1"}, chunked(b"hello world", 4))}) as (base, seen):
        reply = pkg_registry._open(base + "x", {"Accept": "application/json"}, 2.0)
        body = b"".join(iter(lambda: reply.read(3), b""))
        missing = pkg_registry._open(base + "nope", {}, 2.0)
    assert (reply.status, reply.headers["x-a"], body) == (200, "1", b"hello world")
    assert missing.status == 404 and missing.read(10) == b""
    assert seen[0][0] == "/x" and seen[0][1]["Accept"] == "application/json"


@pytest.mark.real_opener
def test_closed_port_raises_oserror():
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://127.0.0.1:{closed_port()}/", timeout=1)
