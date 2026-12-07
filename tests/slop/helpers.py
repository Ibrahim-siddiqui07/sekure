"""Shared helpers for slop tests: temp git repos and a fake ruff on PATH."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(root: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout


def init_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    return root


def commit_all(root: Path, message: str = "c") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def install_fake_ruff(bin_dir: Path, monkeypatch, output: object = (), exit_code: int = 1,
                      record: Path | None = None) -> Path:
    """A `ruff` that prints canned JSON (or raw text) and records its argv. Prepended to PATH (git stays reachable)."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    payload = output if isinstance(output, str) else json.dumps(list(output))
    data = bin_dir / "ruff-output.txt"
    data.write_text(payload, encoding="utf-8")
    record = record or bin_dir / "ruff-argv.json"
    script = bin_dir / "ruff"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"with open({str(record)!r}, 'a') as f: f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        f"sys.stdout.write(open({str(data)!r}).read())\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return record


def ruff_item(path: Path, row: int, code: str, message: str = "msg") -> dict:
    return {"code": code, "filename": str(path), "location": {"row": row, "column": 1}, "message": message}
