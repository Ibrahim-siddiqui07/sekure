"""Routing eval.

offline: precision/recall of the keyword hint matcher (free, runs in CI).
live:    which skill Claude actually invokes, via `claude -p` with this plugin (costs tokens, manual).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sekure import matcher, skills  # noqa: E402

DATASET = ROOT / "evals" / "routing.jsonl"
MIN_PRECISION = 0.95
NONE = "none"
LIVE_TIMEOUT_S = 300


def load_cases(path: Path = DATASET) -> list[dict[str, str]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_offline(cases: list[dict[str, str]], index: tuple[tuple[str, str], ...]) -> dict[str, object]:
    fired = correct = expected = 0
    wrong: list[dict[str, str]] = []
    for case in cases:
        want = case["skill"]
        expected += want != NONE
        hit = matcher.match(case["prompt"], index)
        if hit is None:
            continue
        fired += 1
        if hit.skill == want:
            correct += 1
        else:
            wrong.append({"prompt": case["prompt"], "want": want, "got": hit.skill})
    return {
        "cases": len(cases),
        "fired": fired,
        "correct": correct,
        "precision": correct / fired if fired else 1.0,
        "recall": correct / expected if expected else 1.0,
        "wrong": wrong,
    }


def skill_from_stream(lines: Iterable[str]) -> str:
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
                return str(block.get("input", {}).get("skill", NONE)).split(":")[-1]
    return NONE


def make_fixture(directory: Path, hint: bool) -> Path:
    """A small configured git repo; `hint` toggles the per-prompt keyword hint via the profile."""
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "app.py").write_text("def total(items):\n    return sum(i['price'] for i in items)\n")
    (directory / "test_app.py").write_text("from app import total\n\ndef test_total():\n    assert total([]) == 0\n")
    git = ["git", "-C", str(directory)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "-c", "user.email=eval@sekure", "-c", "user.name=eval", "commit", "-qm", "init"], check=True)
    answers = directory / ".sekure-answers.json"
    answers.write_text(json.dumps({"browser": True, "vault": True, "overrides": {"matcher.enabled": hint}}))
    subprocess.run([sys.executable, "-I", str(ROOT / "bin" / "sekure"), "init", "--root", str(directory),
                    "--answers", str(answers), "--apply"], check=True, capture_output=True)
    answers.unlink()
    return directory


def claude_runner(prompt: str, cwd: Path, model: str) -> list[str]:
    # --setting-sources project: the user's own enabled plugins stay out; only this plugin loads.
    proc = subprocess.run(
        ["claude", "-p", prompt, "--plugin-dir", str(ROOT), "--setting-sources", "project",
         "--output-format", "stream-json", "--verbose", "--permission-mode", "plan", "--model", model],
        capture_output=True, text=True, timeout=LIVE_TIMEOUT_S, check=False, cwd=cwd, stdin=subprocess.DEVNULL,
    )
    return proc.stdout.splitlines()


def score_live(cases: list[dict[str, str]], runner: Callable[[str], list[str]], jobs: int = 1) -> dict[str, object]:
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        got = list(pool.map(lambda c: skill_from_stream(runner(c["prompt"])), cases))
    results = [{"prompt": c["prompt"], "want": c["skill"], "got": g} for c, g in zip(cases, got)]
    correct = sum(r["want"] == r["got"] for r in results)
    return {
        "cases": len(results),
        "accuracy": correct / len(results) if results else 1.0,
        "wrong": [r for r in results if r["want"] != r["got"]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["offline", "live"])
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--limit", type=int, default=0, help="live: only run the first N cases")
    parser.add_argument("--model", default="sonnet", help="live: model alias")
    parser.add_argument("--hint", choices=["on", "off"], default="on", help="live: per-prompt keyword hint")
    parser.add_argument("--jobs", type=int, default=4, help="live: parallel sessions")
    parser.add_argument("--fixture", type=Path, help="live: directory to create the fixture repo in")
    args = parser.parse_args(argv)
    cases = load_cases(args.dataset)
    if args.mode == "offline":
        index = matcher.build_index(skills.load_catalog(ROOT / "skills"))
        result = score_offline(cases, index)
        print(json.dumps(result, indent=2))
        return 0 if result["precision"] >= MIN_PRECISION else 1
    if args.fixture is None:
        parser.error("live mode needs --fixture <new dir>")
    fixture = make_fixture(args.fixture, hint=args.hint == "on")
    selected = cases[: args.limit] if args.limit else cases
    result = score_live(selected, lambda prompt: claude_runner(prompt, fixture, args.model), jobs=args.jobs)
    print(json.dumps({"model": args.model, "hint": args.hint, **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
