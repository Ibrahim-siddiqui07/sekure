import base64
import json
import shutil
import subprocess

import pytest

from sekure.ui import browser as uib

from .fakes import FakeAgentBrowser


@pytest.fixture
def fake(tmp_path, monkeypatch):
    return FakeAgentBrowser(tmp_path, monkeypatch)


def test_session_name_is_valid_and_unique():
    a, b = uib.Session(), uib.Session()
    assert a.name != b.name
    assert uib.SESSION_NAME.fullmatch(a.name)


def test_bad_session_name_refused():
    with pytest.raises(uib.UiError):
        uib.Session(name="no spaces allowed")


def test_every_call_uses_its_session_and_json(tmp_path, monkeypatch):
    seen = []

    def runner(argv, timeout):
        seen.append((argv, timeout))
        return 0, json.dumps({"success": True, "data": {"result": 7}}), ""

    monkeypatch.setattr("sekure.browser.chrome_path", lambda *a, **k: "/c/chrome")
    s = uib.Session(name="t1", runner=runner)
    assert s.eval("1+6") == 7
    argv, timeout = seen[0]
    assert argv[:3] == ["agent-browser", "--executable-path", "/c/chrome"]
    assert argv[3:6] == ["--session", "t1", "--json"]
    assert argv[6:8] == ["eval", "-b"] and base64.b64decode(argv[8]).decode() == "1+6"
    assert timeout == uib.DEFAULT_TIMEOUT


def test_wrapper_commands_and_order(fake, tmp_path):
    shot = tmp_path / "out" / "a.png"
    with uib.Session(name="t2") as s:
        s.open("file:///x/index.html")
        s.viewport(1440, 900)
        s.reduced_motion()
        s.settle("#pricing")
        s.screenshot(shot, selector="#pricing")
        s.screenshot(tmp_path / "full.png", full=True)
        diff = s.diff(shot, tmp_path / "d.png", selector="#pricing")
    assert shot.read_bytes().startswith(b"\x89PNG")
    assert diff == {"mismatchPercentage": 0.0, "differentPixels": 0, "totalPixels": 100, "dimensionMismatch": None}
    calls = fake.calls()
    assert calls[0] == ["open", "--", "file:///x/index.html"]
    assert calls[1] == ["set", "viewport", "1440", "900"]
    assert calls[2] == ["set", "media", "reduced-motion"]
    assert ["wait", "--load", "networkidle", "--timeout", str(uib.NETWORKIDLE_MS)] in calls
    assert ["screenshot", "--", "#pricing", str(shot)] in calls
    assert ["screenshot", "--full", "--", str(tmp_path / "full.png")] in calls
    assert calls[-1] == ["close"]
    settle_js = [base64.b64decode(c[2]).decode() for c in calls if c[0] == "eval"]
    assert any("animation-duration:0s" in js and "transition:none" in js and "caret-color:transparent" in js
               for js in settle_js)
    assert any("document.fonts.ready" in js for js in settle_js)
    assert any('"#pricing"' in js and "scrollIntoView" in js for js in settle_js)


def test_networkidle_timeout_is_not_fatal(fake):
    fake.env("FAKE_AB_FAIL_CMD", "wait")
    with uib.Session(name="t3") as s:
        s.settle(None)
    assert "eval" in fake.commands()


def test_failed_command_raises_ui_error(fake):
    fake.env("FAKE_AB_FAIL_CMD", "open")
    with pytest.raises(uib.UiError, match="open"):
        uib.Session(name="t4").open("https://x.invalid")


def test_eval_failure_hides_page_controlled_text(fake):
    fake.env("FAKE_AB_FAIL_CMD", "eval")
    with pytest.raises(uib.UiError) as err:
        uib.Session(name="t5").eval("x")
    assert "boom" not in str(err.value)


def test_garbage_output_raises(fake):
    fake.env("FAKE_AB_GARBAGE_CMD", "open")
    with pytest.raises(uib.UiError, match="JSON"):
        uib.Session(name="t6").open("https://x.invalid")


def test_oversized_output_raises():
    def runner(argv, timeout):
        return 0, "x" * (uib.MAX_OUTPUT + 1), ""

    with pytest.raises(uib.UiError, match="too large"):
        uib.Session(name="t7", runner=runner).eval("1")


def test_timeout_and_missing_tool_raise_ui_error(monkeypatch):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired("agent-browser", 1)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(uib.UiError, match="timed out"):
        uib.Session(name="t8").eval("1")

    def missing(*a, **k):
        raise FileNotFoundError("agent-browser")

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(uib.UiError, match="not installed"):
        uib.Session(name="t9").eval("1")


def test_close_never_raises(fake):
    fake.env("FAKE_AB_FAIL_CMD", "close")
    uib.Session(name="t10").close()


def test_require_tool(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(uib.UiError, match="sekure setup"):
        uib.require_tool()


def test_real_agent_browser_roundtrip(tmp_path, real_ab):
    page = tmp_path / "p.html"
    page.write_text("<!doctype html><html><body style='margin:0'><section id='s' style='height:40px;"
                    "background:#123'></section></body></html>")
    shot = tmp_path / "s.png"
    with uib.Session() as s:
        s.open(page.as_uri())
        s.viewport(400, 300)
        s.reduced_motion()
        s.settle("#s")
        assert s.eval("matchMedia('(prefers-reduced-motion: reduce)').matches") is True
        assert s.eval("getComputedStyle(document.body).transitionDuration") == "0s"
        s.screenshot(shot, selector="#s")
        diff = s.diff(shot, tmp_path / "d.png", selector="#s")
    assert shot.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert diff["mismatchPercentage"] == 0.0


def _png(width: int, height: int) -> bytes:
    import struct
    import zlib
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\x00" + b"\xc0\x60\x20" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def test_real_settle_waits_for_lazy_media_in_the_section(tmp_path, real_ab):
    """Photos below the fold load only once the section scrolls in; the capture must not shoot the grey placeholder."""
    (tmp_path / "a.png").write_bytes(_png(64, 64))
    page = tmp_path / "p.html"
    page.write_text("<!doctype html><body style='margin:0'><div style='height:9000px'></div><section id='s'>"
                    + "".join(f"<img loading='lazy' src='a.png?{k}' width='64' height='64' alt=''>" for k in range(6))
                    + "</section></body>")
    with uib.Session() as s:
        s.open(page.as_uri())
        s.viewport(400, 300)
        s.settle("#s")
        assert s.eval("[...document.querySelectorAll('#s img')].every(i => i.complete && i.naturalWidth === 64)") is True
