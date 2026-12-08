import shutil
import tempfile

import pytest


@pytest.fixture
def real_ab(monkeypatch):
    """The real agent-browser, or skip. Its socket lives under HOME, which tests point at a long temp path, so give it a
    short socket dir (Unix socket paths are capped at ~104 bytes)."""
    if shutil.which("agent-browser") is None:
        pytest.skip("agent-browser not installed")
    short = tempfile.mkdtemp(prefix="ab", dir="/tmp")
    monkeypatch.setenv("AGENT_BROWSER_SOCKET_DIR", short)
    yield
    shutil.rmtree(short, ignore_errors=True)


@pytest.fixture(autouse=True)
def no_font_network(monkeypatch):
    """Font fetches never reach Google from tests; a test that needs them passes its own opener."""
    def refuse(url, *_args):
        raise AssertionError(f"network in tests: {url}")

    monkeypatch.setattr("sekure.ui.fonts._open", refuse)


class FakeFontServer:
    """Answers the Google Fonts CSS API and font URLs with canned bytes; records every URL."""

    def __init__(self, css_text: str | None = None):
        self.urls: list[str] = []
        self.css = css_text if css_text is not None else GOOGLE_CSS

    def __call__(self, url: str, timeout: float, limit: int) -> bytes:
        self.urls.append(url)
        if url.startswith("https://fonts.googleapis.com/"):
            return self.css.encode()
        if url.startswith("https://raw.githubusercontent.com/") and url.endswith(".txt"):
            return LICENCE_TEXT.encode()
        return b"wOF2" + b"\0" * 32


LICENCE_TEXT = "Copyright 2020 The Example Project Authors\n\n" + "SIL OPEN FONT LICENSE Version 1.1\n" * 8


GOOGLE_CSS = """/* cyrillic */
@font-face { font-family: 'Inter'; font-weight: 400; src: url(https://fonts.gstatic.com/s/inter/cyr400.woff2) format('woff2');
  unicode-range: U+0460-052F; }
/* latin */
@font-face { font-family: 'Inter'; font-weight: 400; src: url(https://fonts.gstatic.com/s/inter/lat400.woff2) format('woff2');
  unicode-range: U+0000-00FF, U+0131; }
@font-face { font-family: 'Inter'; font-weight: 700; src: url(https://fonts.gstatic.com/s/inter/lat700.woff2) format('woff2');
  unicode-range: U+0000-00FF, U+0131; }
@font-face { font-family: 'Inter'; font-weight: 500; src: url(https://evil.example/x.woff2) format('woff2');
  unicode-range: U+0000-00FF; }
"""


@pytest.fixture
def fake_official_hashes(monkeypatch):
    """Pin the fake server's bytes as the official files' hashes, so official fetches can run offline."""
    import hashlib

    from sekure.ui import fonts

    font = hashlib.sha256(b"wOF2" + b"\0" * 32).hexdigest()
    licence = hashlib.sha256(LICENCE_TEXT.encode()).hexdigest()
    pinned = {path: (licence if path.endswith(".txt") else font) for path in fonts.OFFICIAL_SHA256}
    monkeypatch.setattr(fonts, "OFFICIAL_SHA256", pinned)
    return pinned
