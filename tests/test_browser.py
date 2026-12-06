import os
import stat

from sekure import browser


def make_exe(path, executable=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755 if executable else 0o644)
    return path


def no_which(_name):
    return None


def test_env_path_wins(tmp_path):
    exe = make_exe(tmp_path / "chrome")
    other = make_exe(tmp_path / "other")
    got = browser.chrome_path({"AGENT_BROWSER_EXECUTABLE_PATH": str(exe)}, [other], no_which)
    assert got == str(exe)


def test_env_path_ignored_when_missing_or_not_executable(tmp_path):
    bad = make_exe(tmp_path / "bad", executable=False)
    cand = make_exe(tmp_path / "cand")
    for value in (str(tmp_path / "nope"), str(bad), str(tmp_path)):
        assert browser.chrome_path({"AGENT_BROWSER_EXECUTABLE_PATH": value}, [cand], no_which) == str(cand)


def test_first_executable_candidate(tmp_path):
    skip = make_exe(tmp_path / "skip", executable=False)
    first = make_exe(tmp_path / "first")
    second = make_exe(tmp_path / "second")
    assert browser.chrome_path({}, [tmp_path / "gone", skip, first, second], no_which) == str(first)


def test_which_fallback_order(tmp_path):
    seen = []

    def which(name):
        seen.append(name)
        return "/usr/bin/chromium" if name == "chromium" else None

    assert browser.chrome_path({}, [], which) == "/usr/bin/chromium"
    assert seen == ["google-chrome", "google-chrome-stable", "chromium"]


def test_none_when_nothing_found():
    assert browser.chrome_path({}, [], no_which) is None


def test_default_candidates_are_macos_paths():
    cands = [str(c) for c in browser.default_candidates()]
    assert cands[0] == "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    assert cands[1].endswith("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") and cands[1] != cands[0]
    assert cands[2] == "/Applications/Chromium.app/Contents/MacOS/Chromium"


def test_defaults_read_real_env_without_crashing(monkeypatch):
    monkeypatch.setenv("AGENT_BROWSER_EXECUTABLE_PATH", "/definitely/not/here")
    result = browser.chrome_path(candidates=[], which=no_which)
    assert result is None


def test_argv_with_chrome():
    args = ["open", "http://x"]
    argv = browser.agent_browser_argv(args, "/c/chrome")
    assert argv == ["agent-browser", "--executable-path", "/c/chrome", "open", "http://x"]
    assert args == ["open", "http://x"]


def test_argv_without_chrome():
    assert browser.agent_browser_argv(["snapshot", "-i"], None) == ["agent-browser", "snapshot", "-i"]
