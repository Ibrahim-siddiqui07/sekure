"""`sekure` command line. Exit codes: 0 ok, 1 check failed, 2 usage/input error."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, browser, budget, context, detect, doctor, hook_entry, installer, library, matcher, migrate, onboard, paths, skills, state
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


def _backups_root() -> Path:
    return paths.sekure_home() / "backups"


def cmd_migrate_plan(args: argparse.Namespace) -> int:
    print(migrate.render_plan(migrate.build_plan(Path.home(), migrate.load_config(args.stage))))
    return 0


def cmd_migrate_apply(args: argparse.Namespace) -> int:
    plan = migrate.build_plan(Path.home(), migrate.load_config(args.stage))
    backup_id = migrate.apply_plan(plan, Path.home(), _backups_root(), args.plan_hash)
    print(f"applied; backup {backup_id}")
    print(f"undo with: sekure migrate restore {backup_id}")
    return 0


def cmd_migrate_restore(args: argparse.Namespace) -> int:
    migrate.restore(args.id, Path.home(), _backups_root(), force=args.force)
    print(f"restored backup {args.id}")
    return 0


def cmd_migrate_list(_: argparse.Namespace) -> int:
    for backup_id in migrate.list_backups(_backups_root()) or ["no backups"]:
        print(backup_id)
    return 0


def cmd_slop(args: argparse.Namespace) -> int:
    from .slop import report, scan  # deferred: only `sekure slop` pays for the scanner imports

    if args.ratchet is not None:
        outcome = scan.ratchet(_root(args), args.paths, args.ratchet)
        print((report.ratchet_json if args.json else report.render_ratchet)(outcome, args.ratchet).rstrip("\n"))
        return 1 if outcome.worse else _gate_unmeasured(outcome.unmeasured, args.allow_unmeasured)
    result = scan.scan(_root(args), args.paths, base=args.diff)
    scope = "diff" if args.diff is not None else "repo"
    render = report.to_json if args.json else report.render_text
    print(render(result, scope=scope, base=args.diff).rstrip("\n"))
    if not args.fail_under:
        return 0  # a plain report is not a gate
    if result.grade and result.grade > args.fail_under:
        return 1
    return _gate_unmeasured(result.unmeasured, args.allow_unmeasured)


def _gate_unmeasured(unmeasured: dict[str, str], allowed: bool) -> int:
    """A gate must not pass on code its linter never saw: exit 2 unless --allow-unmeasured."""
    if not unmeasured or allowed:
        return 0
    for reason in dict.fromkeys(unmeasured.values()):
        print(f"cannot gate: {reason}", file=sys.stderr)
    return 2


def cmd_skills_list(args: argparse.Namespace) -> int:
    skills_dir = _root(args) / ".claude" / "skills"
    for name in library.list_library():
        print(f"{name} (enabled)" if (skills_dir / name).is_symlink() else name)
    return 0


def cmd_skills_enable(args: argparse.Namespace) -> int:
    print(f"enabled {library.enable(_root(args), args.name)}")
    return 0


def cmd_skills_disable(args: argparse.Namespace) -> int:
    library.disable(_root(args), args.name)
    print(f"disabled {args.name}")
    return 0


def _add_migrate(sub: argparse._SubParsersAction) -> None:
    migrate_p = sub.add_parser("migrate", help="staged, reversible move off overlapping plugins")
    actions = migrate_p.add_subparsers(dest="migrate_cmd", required=True)
    plan_p = actions.add_parser("plan", help="show every change (read-only)")
    plan_p.add_argument("--stage", default="1", help="migration stage from migrate.toml (default 1)")
    plan_p.set_defaults(fn=cmd_migrate_plan)
    apply_p = actions.add_parser("apply", help="back up, then apply the plan")
    apply_p.add_argument("--plan-hash", required=True, help="hash printed by `sekure migrate plan`")
    apply_p.add_argument("--stage", default="1", help="must match the stage that was planned")
    apply_p.set_defaults(fn=cmd_migrate_apply)
    restore_p = actions.add_parser("restore", help="undo an apply from its backup")
    restore_p.add_argument("id")
    restore_p.add_argument("--force", action="store_true", help="displace conflicting paths into the backup")
    restore_p.set_defaults(fn=cmd_migrate_restore)
    actions.add_parser("list", help="list backups").set_defaults(fn=cmd_migrate_list)


def _add_skills(sub: argparse._SubParsersAction) -> None:
    skills_p = sub.add_parser("skills", help="project-scoped skill library")
    actions = skills_p.add_subparsers(dest="skills_cmd", required=True)
    for name, fn, help_text, takes_name in (
        ("list", cmd_skills_list, "list library skills", False),
        ("enable", cmd_skills_enable, "link a library skill into this project", True),
        ("disable", cmd_skills_disable, "unlink a library skill from this project", True),
    ):
        p = actions.add_parser(name, help=help_text)
        p.set_defaults(fn=fn)
        p.add_argument("--root", help="project directory (default: cwd)")
        if takes_name:
            p.add_argument("name")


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
    slop = add("slop", cmd_slop, "slop grade and fix list (uncalibrated)", root=True)
    slop.add_argument("paths", nargs="*", help="files or directories (default: the whole project)")
    mode = slop.add_mutually_exclusive_group()
    mode.add_argument("--diff", metavar="BASE", help="report only lines changed since BASE, plus untracked files")
    mode.add_argument("--ratchet", metavar="BASE", help="exit 1 if any changed file has more findings than at BASE")
    slop.add_argument("--json", action="store_true")
    slop.add_argument("--fail-under", choices=list("ABCDE"), help="exit 1 when the grade is worse than this")
    slop.add_argument("--allow-unmeasured", action="store_true",
                      help="let --ratchet/--fail-under pass when a changed language's linter did not run (else exit 2)")
    _add_migrate(sub)
    _add_skills(sub)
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
