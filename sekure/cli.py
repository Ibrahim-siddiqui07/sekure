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


def _ui(run):
    """UI commands import lazily (hooks never pay for them) and map tool failures to exit 2."""
    def wrapped(args: argparse.Namespace) -> int:
        import http.client

        from .ui.browser import UiError
        from .ui.similarity import SimilarityError

        try:
            return run(args)
        except (UiError, SimilarityError) as exc:
            print(f"sekure: {exc}", file=sys.stderr)
            return 2
        except http.client.HTTPException as exc:
            print(f"sekure: invalid HTTP response ({type(exc).__name__}: {str(exc)[:120]})", file=sys.stderr)
            return 2
    return wrapped


@_ui
def cmd_ui_roots(args: argparse.Namespace) -> int:
    from .ui import browser as uib, capture as uic

    uib.require_tool()
    run_id, found, tiles = uic.roots(args.url)
    print(f"run {run_id}: {len(found)} candidate sections")
    print("labelled tiles (view the one each section is on):")
    for number, path in enumerate(tiles, 1):
        print(f"  tile {number}: {path}")
    for item in found:
        print(f"  {item['label']} (tile {item['tile']}): y={item['y']:.0f} {item['w']:.0f}x{item['h']:.0f}  "
              f"{item['selector']}")
    print(f"next: sekure ui capture {args.url} --selector '<selector>' --run {run_id}")
    return 0


@_ui
def cmd_ui_capture(args: argparse.Namespace) -> int:
    from .ui import browser as uib, capture as uic

    uib.require_tool()
    run_id = uic.capture(args.url, args.selector, run_id=args.run)
    data = uic.load_capture(run_id)
    widths = sorted(data["widths"], key=int, reverse=True)
    print(f"run {run_id}: captured {args.selector or 'body'} at {', '.join(widths)}px")
    for width, cap in ((w, data["widths"][w]) for w in widths):
        unstable = sum(el["u"] for el in cap["els"])
        cut = f" (cut at {len(cap['els'])} of {cap['total']})" if cap["total"] > len(cap["els"]) else ""
        print(f"  {width}px: section {cap['root']['w']:.0f}x{cap['root']['h']:.0f}, {len(cap['els'])} elements{cut}, "
              f"{unstable} unstable, flake {cap['flake']}%")
        print(f"    screenshot {cap['shot']}\n    map        {cap['map']}")
    print(f"next: sekure ui tokens {run_id} --out <master dir>")
    return 0


@_ui
def cmd_ui_tokens(args: argparse.Namespace) -> int:
    from .ui import fonts as uif, tokens as uit

    try:
        path, notes = uit.write_tokens(args.run, Path(args.out) if args.out else None, fetch=not args.no_font,
                                       font=args.font)
    except uif.FontError as exc:
        print(f"sekure: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {path}")
    for note in notes:
        print(f"font: {note}")
    print(path.read_text(encoding="utf-8"), end="")
    return 0


@_ui
def cmd_ui_check(args: argparse.Namespace) -> int:
    from .ui import browser as uib, check as uck

    uib.require_tool()
    report = uck.check(Path(args.master), args.run, Path(args.manifest) if args.manifest else None,
                       accept_gap=args.accept_font_gap)
    print(json.dumps(report, indent=1, sort_keys=True) if args.json else uck.render(report))
    return 0 if report["passed"] else 1


@_ui
def cmd_ui_port(args: argparse.Namespace) -> int:
    from .ui import port as uip

    project = Path(args.project)
    stack = uip.detect(project)
    print(f"stack: {stack.describe()}")
    for path in uip.emit(stack, args.run, project, force=args.force):
        print(f"wrote {path.relative_to(project.resolve()) if path.is_absolute() else path}")
    print(f"next: write the components, a preview route that renders the master's section, then "
          f"sekure ui port-check {args.project} --run {args.run} --master <master.html> --route <route>")
    return 0


@_ui
def cmd_ui_port_check(args: argparse.Namespace) -> int:
    from .ui import browser as uib, portcheck as upc

    uib.require_tool()
    report = upc.check(Path(args.project), args.run, Path(args.master), args.route, build=not args.no_build,
                       run_project=args.run_project, keep_env=args.keep_env)
    print(json.dumps(report, indent=1, sort_keys=True) if args.json else upc.render(report))
    return 0 if report["passed"] else 1


def _point(text: str) -> tuple[float, float]:
    from .ui.browser import UiError

    try:
        x, y = (float(v) for v in text.split(","))
    except ValueError:
        raise UiError(f"--at wants x,y in section pixels, got {text!r}") from None
    return x, y


@_ui
def cmd_ui_inspect(args: argparse.Namespace) -> int:
    from .ui import inspector as uin

    listing = uin.inspect(args.run, args.region, args.width, _point(args.at) if args.at else None)
    print(json.dumps(listing, indent=1, sort_keys=True) if args.json else uin.render_inspect(listing))
    return 0


@_ui
def cmd_ui_pick(args: argparse.Namespace) -> int:
    from .ui import browser as uib, palette as upa

    if (args.at is None) == (args.region is None):
        print("sekure: give --at x,y or --region <id>", file=sys.stderr)
        return 2
    uib.require_tool()
    out = upa.pick(args.run, at=_point(args.at) if args.at else None, width=args.width, region=args.region,
                   count=args.palette)
    if args.json:
        print(json.dumps(out, indent=1, sort_keys=True))
    elif "hex" in out:
        print(f"{out['hex']} rgb({', '.join(map(str, out['rgb']))}) at {args.at} ({out['width']}px)")
    else:
        print(f"{args.region} at {out['width']}px:")
        for colour in out["palette"]:
            print(f"  {colour['hex']}  {colour['share']:.0%}")
    return 0


@_ui
def cmd_ui_fixlist(args: argparse.Namespace) -> int:
    from .ui import inspector as uin

    items = uin.fixlist(args.run)
    print(json.dumps(items, indent=1, sort_keys=True) if args.json else uin.render_fixlist(items))
    return 0


def _add_ui(sub: argparse._SubParsersAction) -> None:
    ui_p = sub.add_parser("ui", help="UI pipeline: match a reference section in plain HTML/CSS")
    actions = ui_p.add_subparsers(dest="ui_cmd", required=True)
    roots_p = actions.add_parser("roots", help="list candidate sections of a page (structural selectors + map)")
    roots_p.add_argument("url")
    roots_p.set_defaults(fn=cmd_ui_roots)
    capture_p = actions.add_parser("capture", help="numbers-only capture of a section at 1440/768/390")
    capture_p.add_argument("url")
    capture_p.add_argument("--selector", help="CSS selector of the section root (default: body)")
    capture_p.add_argument("--run", help="reuse a run id (e.g. from `sekure ui roots`)")
    capture_p.set_defaults(fn=cmd_ui_capture)
    tokens_p = actions.add_parser("tokens", help="derive tokens.css from a capture")
    tokens_p.add_argument("run")
    tokens_p.add_argument("--out", help="also write tokens.css into this folder")
    tokens_p.add_argument("--no-font", action="store_true",
                          help="do not fetch the chosen free font into the run")
    tokens_p.add_argument("--font", help="use this family from the font table for the main font (e.g. after a "
                                         "font-unavailable finding)")
    tokens_p.set_defaults(fn=cmd_ui_tokens)
    check_p = actions.add_parser("check", help="one round: capture the master, run gates and the structural match")
    check_p.add_argument("master", help="the master's HTML file")
    check_p.add_argument("--run", required=True)
    check_p.add_argument("--manifest", help="default: manifest.json next to the master")
    check_p.add_argument("--json", action="store_true")
    check_p.add_argument("--accept-font-gap", action="store_true",
                         help="accept a font-unavailable gap explicitly (the report records it)")
    check_p.set_defaults(fn=cmd_ui_check)
    port_p = actions.add_parser("port", help="detect the project's stack and write the run's tokens and fonts into it")
    port_p.add_argument("project")
    port_p.add_argument("--run", required=True)
    port_p.add_argument("--force", action="store_true", help="overwrite sekure/ files that were changed since")
    port_p.set_defaults(fn=cmd_ui_port)
    pc_p = actions.add_parser("port-check", help="one port round: build, serve, and diff the port against the master")
    pc_p.add_argument("project")
    pc_p.add_argument("--run", required=True)
    pc_p.add_argument("--master", required=True, help="the master's HTML file")
    pc_p.add_argument("--route", default="/sekure-preview", help="path of the preview route (default /sekure-preview)")
    pc_p.add_argument("--no-build", action="store_true", help="serve the existing build")
    pc_p.add_argument("--run-project", action="store_true",
                      help="consent to running the project's own build and server (its configs, plugins and "
                           "dependencies execute on this machine); ask the user first")
    pc_p.add_argument("--keep-env", action="store_true",
                      help="pass secret-looking environment variables to the build and server too")
    pc_p.add_argument("--json", action="store_true")
    pc_p.set_defaults(fn=cmd_ui_port_check)
    inspect_p = actions.add_parser("inspect", help="every element of one region, reference and master paired, "
                                                   "with the differences as suggested CSS (latest round)")
    inspect_p.add_argument("run")
    inspect_p.add_argument("--region", required=True, help="the region's data-ref id from the manifest")
    inspect_p.add_argument("--width", help="default: the widest width")
    inspect_p.add_argument("--at", help="x,y in region pixels: only the elements under that point")
    inspect_p.add_argument("--json", action="store_true")
    inspect_p.set_defaults(fn=cmd_ui_inspect)
    pick_p = actions.add_parser("pick", help="eyedropper: the reference screenshot's colour at a point, or a "
                                             "region's main colours")
    pick_p.add_argument("run")
    pick_p.add_argument("--at", help="x,y in section pixels")
    pick_p.add_argument("--region", help="e<N> or a manifest id: list its main colours by area")
    pick_p.add_argument("--palette", type=int, default=5, help="how many colours (default 5)")
    pick_p.add_argument("--width", help="default: the widest width")
    pick_p.add_argument("--json", action="store_true")
    pick_p.set_defaults(fn=cmd_ui_pick)
    fix_p = actions.add_parser("fixlist", help="the latest round as an ordered to-do list with suggested CSS")
    fix_p.add_argument("run")
    fix_p.add_argument("--json", action="store_true")
    fix_p.set_defaults(fn=cmd_ui_fixlist)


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
    _add_ui(sub)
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
