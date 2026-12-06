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


def claude_runner(prompt: str) -> list[str]:
    proc = subprocess.run(
        ["claude", "-p", prompt, "--plugin-dir", str(ROOT), "--output-format", "stream-json",
         "--verbose", "--permission-mode", "plan"],
        capture_output=True, text=True, timeout=LIVE_TIMEOUT_S, check=False,
    )
    return proc.stdout.splitlines()


def score_live(cases: list[dict[str, str]], runner: Callable[[str], list[str]]) -> dict[str, object]:
    results = [{"prompt": c["prompt"], "want": c["skill"], "got": skill_from_stream(runner(c["prompt"]))} for c in cases]
    correct = sum(r["want"] == r["got"] for r in results)
    return {
        "cases": len(results),
        "accuracy": correct / len(results) if results else 1.0,
        "wrong": [r for r in results if r["want"] != r["got"]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["offline", "live"])
    parser.add_argument("--limit", type=int, default=0, help="live: only run the first N cases")
    args = parser.parse_args(argv)
    cases = load_cases()
    if args.mode == "offline":
        index = matcher.build_index(skills.load_catalog(ROOT / "skills"))
        result = score_offline(cases, index)
        print(json.dumps(result, indent=2))
        return 0 if result["precision"] >= MIN_PRECISION else 1
    selected = cases[: args.limit] if args.limit else cases
    print(json.dumps(score_live(selected, claude_runner), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
