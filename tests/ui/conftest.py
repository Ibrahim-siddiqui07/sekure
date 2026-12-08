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
