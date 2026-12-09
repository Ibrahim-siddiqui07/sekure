"""A fake `agent-browser` on PATH: logs each call and answers with canned JSON, so UI orchestration runs without Chrome."""
from __future__ import annotations

import base64
import json
import os
import struct
import sys
import zlib
from pathlib import Path

SCRIPT = r'''#!{python}
import base64, json, os, struct, sys, time, zlib

def png(path):
    raw = b"\x00\xff\xff\xff"
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    body = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    body += chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(body)

args = sys.argv[1:]
rest = []
i = 0
while i < len(args):
    if args[i] in ("--executable-path", "--session"):
        i += 2
        continue
    if args[i] == "--json":
        i += 1
        continue
    rest.append(args[i])
    i += 1
env = os.environ
with open(env["FAKE_AB_LOG"], "a") as fh:
    fh.write(json.dumps(rest) + "\n")
state_path = env["FAKE_AB_STATE"]
state = json.load(open(state_path)) if os.path.exists(state_path) else {"width": 0}
cmd = rest[0] if rest else ""
if env.get("FAKE_AB_SLEEP_CMD") == cmd:
    time.sleep(5)
if env.get("FAKE_AB_FAIL_CMD") == cmd:
    print(json.dumps({"success": False, "data": None, "error": "boom " + cmd}))
    sys.exit(1)
if env.get("FAKE_AB_GARBAGE_CMD") == cmd:
    print("not json at all")
    sys.exit(0)
data = {"lifecycle": {}}
positional = [a for a in rest if a != "--" and not a.startswith("--")]
if cmd == "open":
    state["url"] = positional[1] if len(positional) > 1 else ""
if cmd == "set" and rest[1] == "viewport":
    state["width"] = int(rest[2])
elif cmd == "eval":
    script = base64.b64decode(rest[rest.index("-b") + 1]).decode()
    if "__SEKURE_CAPTURE__" in script:
        table = json.load(open(env["FAKE_AB_CAPTURES"]))
        key = "master" if '"withRefs": true' in script else "ref"
        if key == "master" and "port" in table and state.get("url", "").startswith("http"):
            key = "port"
        result = table[key].get(str(state["width"]), table[key].get("*"))
    elif "__SEKURE_ROOTS__" in script:
        result = json.load(open(env["FAKE_AB_ROOTS"]))
    elif "__SEKURE_PORT_A11Y__" in script:
        result = json.loads(env.get("FAKE_AB_PORT_A11Y", '{"main": 1, "img": [], "controls": [], "focusables": 2, '
                                                         '"focusVisible": 1, "animated": 0, "reducedMotion": 0}'))
    elif "__SEKURE_REDPX__" in script:
        count = int(script.split("__SEKURE_REDPX__ ", 1)[1].split(" ", 1)[0])
        result = [float(env.get("FAKE_AB_REDPX", "0"))] * count
    elif "__SEKURE_PALETTE__" in script:
        count = int(script.split("__SEKURE_PALETTE__ ", 1)[1].split(" ", 1)[0])
        crops = json.loads(env.get("FAKE_AB_PALETTE", "null")) or [[[200, 120, 60, 90], [30, 30, 30, 10]]] * count
        result = [[sum(b[3] for b in crop) + int(env.get("FAKE_AB_PALETTE_REST", "0")), crop] for crop in crops]
    elif "__SEKURE_STRUCTURES__" in script:
        count = int(script.split("__SEKURE_STRUCTURES__ ", 1)[1].split(" ", 1)[0])
        result = json.loads(env.get("FAKE_AB_STRUCTURES", "null")) or [[] for _ in range(count)]
    elif "__SEKURE_SSIM__" in script:
        count = int(script.split("__SEKURE_SSIM__ ", 1)[1].split(" ", 1)[0])
        result = [float(env.get("FAKE_AB_SSIM", "0.97"))] * count
    else:
        result = env.get("FAKE_AB_EVAL_RESULT", "true")
        result = json.loads(result)
    data["result"] = result
    data["origin"] = "https://example.invalid/should-not-be-stored"
elif cmd == "screenshot":
    png(positional[-1])
    data["path"] = positional[-1]
elif cmd == "diff":
    out = rest[rest.index("--output") + 1]
    if env.get("FAKE_AB_DIM"):
        data.update({"dimensionMismatch": {"actual": {"width": 1440, "height": 700},
                                           "expected": {"width": 1440, "height": 520}},
                     "mismatchPercentage": 100.0, "differentPixels": 100, "totalPixels": 100, "match": False})
    else:
        mismatch = float(env.get("FAKE_AB_MISMATCH", "0"))
        if mismatch or not env.get("FAKE_AB_REAL_DIFF"):
            png(out)   # the real tool writes no diff image when the screenshots are identical
        data.update({"diffPath": out, "mismatchPercentage": float(env.get("FAKE_AB_MISMATCH", "0")),
                     "differentPixels": 0, "totalPixels": 100, "match": True})
with open(state_path, "w") as fh:
    json.dump(state, fh)
sys.stderr.write("warning: chrome is one patch behind\n")
print(json.dumps({"success": True, "data": data, "error": None}))
'''


class FakeAgentBrowser:
    def __init__(self, tmp: Path, monkeypatch) -> None:
        self.dir = tmp / "fake-ab"
        (self.dir / "bin").mkdir(parents=True)
        exe = self.dir / "bin" / "agent-browser"
        exe.write_text(SCRIPT.replace("{python}", sys.executable))
        exe.chmod(0o755)
        self.log = self.dir / "calls.jsonl"
        self.captures = self.dir / "captures.json"
        self.roots = self.dir / "roots.json"
        self.monkeypatch = monkeypatch
        monkeypatch.setenv("PATH", f"{self.dir / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}")
        monkeypatch.setenv("FAKE_AB_LOG", str(self.log))
        monkeypatch.setenv("FAKE_AB_STATE", str(self.dir / "state.json"))
        monkeypatch.setenv("FAKE_AB_CAPTURES", str(self.captures))
        monkeypatch.setenv("FAKE_AB_ROOTS", str(self.roots))
        monkeypatch.setattr("sekure.browser.chrome_path", lambda *a, **k: None)
        self.set_captures({"*": None}, {"*": None})

    def set_captures(self, ref: dict, master: dict, port: dict | None = None) -> None:
        table = {"ref": ref, "master": master}
        if port is not None:
            table["port"] = port    # captures of pages opened over http (the served port)
        self.captures.write_text(json.dumps(table))

    def set_roots(self, roots: object) -> None:
        self.roots.write_text(json.dumps(roots))

    def env(self, name: str, value: str) -> None:
        self.monkeypatch.setenv(name, value)

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def commands(self) -> list[str]:
        return [call[0] for call in self.calls()]

    def scripts(self) -> list[str]:
        """The scripts passed to `eval`, decoded."""
        return [base64.b64decode(call[call.index("-b") + 1]).decode() for call in self.calls()
                if call and call[0] == "eval" and "-b" in call]


def tiny_png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b""))
