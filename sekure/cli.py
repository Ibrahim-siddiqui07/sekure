"""`sekure` command line. Exit codes: 0 ok, 1 check failed, 2 usage/input error."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, browser, budget, context, detect, doctor, hook_entry, installer, matcher, onboard, paths, skills, state
from .profile import ProfileError, build_profile, load_profile


def core_rules_path() -> Path:
    return paths.package_dir() / "templates" / "agents_core.md"


def _root(args: argparse.Namespace) -> Path:
    return paths.find_project_root(Path(args.root or Path.cwd()))


def cmd_version(_: argparse.Namespace) -> int:
    print(__version__)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    results = doctor.probe_all(doctor.load_registry())
    doctor.write_cache(results)
    if args.json:
        print(json.dumps({n: asdict(r) for n, r in results.items()}, indent=2))
    else:
        for name, r in results.items():
            print(f"{'ok ' if r.ok else 'MISSING'} {name} {r.version}")
    return 0 if all(r.ok for r in results.values()) else 1


def cmd_setup(args: argparse.Namespace) -> int:
    registry = doctor.load_registry()
    chrome = browser.chrome_path()
    if chrome:
        print(f"reusing system Chrome: {chrome} (skipping ~684MB download)")
    plan = installer.install_plan(registry, doctor.probe_all(registry), chrome)
    for step in plan:
        print("would run:" if not args.yes else "running:", " ".join(step))
    failed = installer.run_plan(plan) if args.yes else None
    if failed:
        print(f"failed: {' '.join(failed)}", file=sys.stderr)
        return 1
    if args.statusline:
        change = installer.statusline_change(Path.home() / ".claude" / "settings.json")
        if change is None:
            print("statusLine already set; chain `sekure statusline` into your own command if you want it.")
        else:
            print(onboard.render_diff([change], change.path.parent))
            if args.yes:
                onboard.apply_changes([change], change.path.parent)
    if args.yes:
        doctor.write_cache(doctor.probe_all(registry))
    return 0


_exec = os.execvp


def cmd_browser(args: argparse.Namespace) -> int:
    if shutil.which("agent-browser") is None:
        print("agent-browser not installed; run: sekure setup", file=sys.stderr)
        return 2
    argv = browser.agent_browser_argv(args.args, browser.chrome_path())
    _exec(argv[0], argv)
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    root = _root(args)
    stack = detect.detect_stack(root)
    print(json.dumps({"stack": asdict(stack), "critical_paths": list(detect.detect_critical_paths(root))}, indent=2))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = _root(args)
    answers = onboard.Answers.from_dict(json.loads(Path(args.answers).read_text(encoding="utf-8")))
    changes = onboard.plan_changes(root, answers, core_rules_path().read_text(encoding="utf-8"), __version__)
    if not changes:
        print("no changes")
        return 0
    print(onboard.render_diff(changes, root))
    if args.apply:
        onboard.apply_changes(changes, root)
        print(f"applied {len(changes)} change(s)")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    prof = load_profile(_root(args))
    if prof is None:
        print("not configured (no .sekure/profile.toml)", file=sys.stderr)
        return 1
    print(json.dumps(asdict(prof), indent=2, default=list))
    return 0


def cmd_budget(args: argparse.Namespace) -> int:
    # Worst case: configured, OFF, version mismatch, tools unchecked -> every optional line renders.
    worst = build_profile({"sekure_version": "0.0.0"})
    sample = context.render_session_context(worst, skills.load_catalog(paths.skills_dir()), None, True, __version__)
    report = budget.measure(Path(args.agents_md), paths.skills_dir(), paths.agents_dir(), sample)
    print(json.dumps({**asdict(report), "total": report.total}, indent=2))
    problems = report.violations()
    for problem in problems:
        print(f"OVER BUDGET {problem}")
    return 1 if problems else 0


def _set_state(args: argparse.Namespace, **changes: object) -> int:
    root = _root(args)
    state.write_state(root, state.read_state(root).with_changes(**changes))
    return 0


def cmd_step(args: argparse.Namespace) -> int:
    if not state.STEP_PATTERN.fullmatch(args.name):
        print(f"sekure: step must match {state.STEP_PATTERN.pattern}", file=sys.stderr)
        return 2
    return _set_state(args, step=args.name)


def cmd_match(args: argparse.Namespace) -> int:
    hit = matcher.match(args.prompt, matcher.build_index(skills.load_catalog(paths.skills_dir())))
    print(hit.skill if hit else "-")
    return 0


def cmd_statusline(_: argparse.Namespace) -> int:
    return hook_entry.statusline(sys.stdin, sys.stdout)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sekure")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn, help_text: str, root: bool = False) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(fn=fn)
        if root:
            p.add_argument("--root", help="project directory (default: cwd)")
        return p

    add("version", cmd_version, "print version")
    add("doctor", cmd_doctor, "check external tools").add_argument("--json", action="store_true")
    setup = add("setup", cmd_setup, "one-time machine setup")
    setup.add_argument("--yes", action="store_true", help="actually install / write")
    setup.add_argument("--statusline", action="store_true", help="also offer the status line")
    add("browser", cmd_browser, "run agent-browser, reusing the system Chrome").add_argument("args", nargs=argparse.REMAINDER)
    add("detect", cmd_detect, "detect stack and critical paths", root=True)
    init = add("init", cmd_init, "write project files from interview answers", root=True)
    init.add_argument("--answers", required=True, help="JSON file with interview answers")
    init.add_argument("--apply", action="store_true", help="write files (default: diff only)")
    add("profile", cmd_profile, "show effective profile", root=True)
    add("budget", cmd_budget, "check always-on token budget").add_argument("--agents-md", default="AGENTS.md")
    add("off", lambda a: _set_state(a, off=True), "pause warnings and hints", root=True)
    add("on", lambda a: _set_state(a, off=False), "resume", root=True)
    step = add("step", cmd_step, "set current step (status line)", root=True)
    step.add_argument("name")
    add("match", cmd_match, "debug: which skill a prompt routes to").add_argument("prompt")
    add("statusline", cmd_statusline, "status line command (reads Claude Code JSON on stdin)")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw = sys.argv[1:] if argv is None else argv
    if raw[:1] == ["browser"]:  # pass every flag through to agent-browser untouched
        args = argparse.Namespace(fn=cmd_browser, args=raw[1:])
    else:
        args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (ProfileError, onboard.OnboardError, skills.SkillError, OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"sekure: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
