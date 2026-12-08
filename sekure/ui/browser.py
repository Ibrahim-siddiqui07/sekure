"""Argv-only wrapper over agent-browser for the UI pipeline: one named session, JSON replies, per-call timeouts."""
from __future__ import annotations

import base64
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .. import browser

DEFAULT_TIMEOUT = 30.0
OPEN_TIMEOUT = 60.0
NETWORKIDLE_MS = 8000
MAX_OUTPUT = 16 * 1024 * 1024
MAX_ERROR_CHARS = 200
SESSION_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")

# Finite animations jump to their end state (fill-mode survives); transitions and the caret are off.
ANTI_FLAKE_CSS = (
    "*,*::before,*::after{animation-duration:0s!important;animation-delay:0s!important;"
    "animation-iteration-count:1!important;transition:none!important;caret-color:transparent!important;"
    "scroll-behavior:auto!important}"
)

_SETTLE_JS = """(async (sel, css) => {
  if (!document.getElementById('__sekure_ui_style')) {
    const style = document.createElement('style');
    style.id = '__sekure_ui_style';
    style.textContent = css;
    (document.head || document.documentElement).appendChild(style);
  }
  await document.fonts.ready;
  const root = sel ? document.querySelector(sel) : null;
  if (root) {
    for (const el of document.querySelectorAll('body *')) {
      if (root.contains(el) || el.contains(root)) continue;
      const pos = getComputedStyle(el).position;
      if (pos === 'fixed' || pos === 'sticky') el.style.setProperty('visibility', 'hidden', 'important');
    }
    root.scrollIntoView({block: 'start'});
    // photos and videos below the fold start loading only now: wait (capped) so the shot isn't of their placeholders
    const media = [...root.querySelectorAll('img')].map(i => { i.loading = 'eager'; return i.decode().catch(() => 0); });
    for (const v of root.querySelectorAll('video')) {
      if (v.readyState < 2) media.push(new Promise(r => { v.addEventListener('loadeddata', r, {once: true}); v.addEventListener('error', r, {once: true}); }));
    }
    await Promise.race([Promise.all(media), new Promise(r => setTimeout(r, %d))]);
  } else {
    window.scrollTo(0, 0);
  }
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  return true;
})(%s, %s)"""
MEDIA_WAIT_MS = 6000

Runner = Callable[[list[str], float], "tuple[int, str, str]"]


class UiError(RuntimeError):
    """agent-browser is missing, timed out, or answered with an error."""


def require_tool() -> None:
    if shutil.which("agent-browser") is None:
        raise UiError("agent-browser not installed; run: sekure setup")


def _subprocess_runner(argv: list[str], timeout: float) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise UiError(f"agent-browser {argv_command(argv)} timed out after {timeout:.0f}s") from exc
    except FileNotFoundError as exc:
        raise UiError("agent-browser not installed; run: sekure setup") from exc
    return proc.returncode, proc.stdout, proc.stderr


def argv_command(argv: list[str]) -> str:
    try:
        return argv[argv.index("--json") + 1]
    except (ValueError, IndexError):
        return "?"


def _parse_reply(out: str) -> dict:
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if isinstance(reply, dict):
                return reply
    raise UiError("agent-browser did not answer with JSON")


def _short(text: object) -> str:
    flat = " ".join(str(text).split())
    return flat[:MAX_ERROR_CHARS]


class Session:
    """One agent-browser session. Use as a context manager so the browser is always closed."""

    def __init__(self, name: str | None = None, runner: Runner | None = None) -> None:
        name = name or f"sekure-ui-{secrets.token_hex(4)}"
        if not SESSION_NAME.fullmatch(name):
            raise UiError(f"invalid session name {name!r}")
        self.name = name
        self._runner = runner or _subprocess_runner
        self._chrome = browser.chrome_path()

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _run(self, args: list[str], timeout: float = DEFAULT_TIMEOUT, hide_error: bool = False) -> dict:
        argv = browser.agent_browser_argv(["--session", self.name, "--json", *args], self._chrome)
        _code, out, _err = self._runner(argv, timeout)
        if len(out) > MAX_OUTPUT:
            raise UiError(f"agent-browser {args[0]} output too large ({len(out)} bytes)")
        reply = _parse_reply(out)
        if not reply.get("success"):
            detail = "the page script failed" if hide_error else _short(reply.get("error"))
            raise UiError(f"agent-browser {args[0]} failed: {detail}")
        data = reply.get("data")
        return data if isinstance(data, dict) else {}

    def open(self, url: str) -> None:
        self._run(["open", "--", url], timeout=OPEN_TIMEOUT)

    def viewport(self, width: int, height: int) -> None:
        self._run(["set", "viewport", str(int(width)), str(int(height))])

    def reduced_motion(self) -> None:
        self._run(["set", "media", "reduced-motion"])

    def wait_networkidle(self) -> bool:
        """Bounded and non-fatal: pages with analytics or sockets never go idle."""
        try:
            self._run(["wait", "--load", "networkidle", "--timeout", str(NETWORKIDLE_MS)],
                      timeout=NETWORKIDLE_MS / 1000 + DEFAULT_TIMEOUT)
        except UiError:
            return False
        return True

    def settle(self, selector: str | None) -> None:
        """Wait for the network, disable motion, await fonts, hide fixed overlays, scroll the root into view."""
        self.wait_networkidle()
        self.eval(_SETTLE_JS % (MEDIA_WAIT_MS, json.dumps(selector), json.dumps(ANTI_FLAKE_CSS)))

    def eval(self, script: str, timeout: float = DEFAULT_TIMEOUT) -> object:
        encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
        return self._run(["eval", "-b", encoded], timeout=timeout, hide_error=True).get("result")

    def screenshot(self, path: Path, selector: str | None = None, full: bool = False) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        args = ["screenshot", *(["--full"] if full else []), "--", *([selector] if selector else []), str(path)]
        self._run(args)
        return path

    def diff(self, baseline: Path, output: Path, selector: str | None = None) -> dict:
        args = ["diff", "screenshot", "--baseline", str(baseline), "--output", str(output)]
        if selector:
            args += ["--selector", selector]
        data = self._run(args)
        return {key: data.get(key) for key in ("mismatchPercentage", "differentPixels", "totalPixels",
                                                "dimensionMismatch")}

    def close(self) -> None:
        try:
            self._run(["close"])
        except UiError:
            pass
