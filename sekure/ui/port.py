"""UI-2 port: detect the project's stack, write the master's tokens and fonts into it, and gate the port against
the master (pixel diff per width, per-region diff, 1 px boxes, and the Part A precision checks).

Project files are untrusted input: Sekure reads package.json and the configs as size-capped data. `port-check` does run
the project's own build and server, which execute its configs, plugins and dependencies; it needs --run-project
(the user's consent) and withholds secret-looking environment variables unless --keep-env is given. Every write
goes through fsutil.safe_write. Font binaries come from the run directory (fetched by `sekure ui tokens`), never from
the network here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .. import fsutil
from . import capture as cap
from . import fonts as fontlib
from .browser import UiError

MAX_CONFIG_BYTES = 1024 * 1024
CSS_CANDIDATES = ("app/globals.css", "src/app/globals.css", "src/index.css", "src/styles/globals.css",
                  "styles/globals.css", "src/main.css", "src/style.css", "src/App.css")
TAILWIND_V3_CONFIGS = ("tailwind.config.js", "tailwind.config.cjs", "tailwind.config.mjs", "tailwind.config.ts")
LOCKFILES = (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"), ("bun.lock", "bun"),
             ("package-lock.json", "npm"))
TOKEN_ALIASES = (("colors", "--color-", "--color-c"), ("text", "--text-", "--text-t"),
                 ("leading", "--leading-", "--leading-l"), ("space", "--space-", "--spacing-s"),
                 ("radius", "--radius-", "--radius-r"), ("shadow", "--shadow-", "--shadow-sh"))
_VERSION = re.compile(r"\d+")
# environment variable names withheld from the project's build and server unless --keep-env
SECRET_ENV = re.compile(r"(?i)token|secret|key|passw(or)?d|credential|auth|private|session|cookie")


def build_env(keep: bool = False) -> tuple[dict[str, str], int]:
    """The environment for the project's build and server, and how many variables were withheld."""
    import os

    env = dict(os.environ)
    if keep:
        return env, 0
    kept = {name: value for name, value in env.items() if not SECRET_ENV.search(name)}
    return kept, len(env) - len(kept)


def consent_text(stack: "Stack") -> str:
    tool = stack.framework
    serve = "start" if tool == "next" else "preview"
    return (f"port-check runs the project's own code: `{tool} build` and `{tool} {serve}` execute its "
            f"{tool} config, plugins and every dependency in node_modules on this machine, so ask the user first, then "
            "rerun with --run-project (secret-looking environment variables are withheld unless --keep-env).")


class PortError(UiError):
    """The project is not a stack the port understands, or its files cannot be used."""


@dataclass(frozen=True)
class Stack:
    framework: str              # next | vite
    version: str
    tailwind: int | None        # 4, 3 or None
    app_dir: str | None         # next app router folder: app or src/app
    css_entry: str | None
    package_manager: str

    def describe(self) -> str:
        name = {"next": "Next.js", "vite": "Vite"}[self.framework]
        parts = [f"{name} {self.version}".strip(), f"Tailwind CSS v{self.tailwind}" if self.tailwind else "plain CSS"]
        where = []
        if self.app_dir:
            where.append(f"app router in {self.app_dir}/")
        if self.css_entry:
            where.append(f"CSS entry {self.css_entry}")
        return ", ".join(parts) + (f" ({', '.join(where)})" if where else "") + f", {self.package_manager}"

    @property
    def sekure_dir(self) -> str:
        return f"{self.app_dir}/sekure" if self.app_dir else "src/sekure"


def _read(path: Path) -> str | None:
    data = fsutil.read_capped(path, MAX_CONFIG_BYTES)
    if data is None:
        return None
    if len(data) > MAX_CONFIG_BYTES:
        raise PortError(f"{path.name} is too large to read")
    return data.decode("utf-8", errors="replace")


def _major(spec: str) -> int | None:
    match = _VERSION.search(spec or "")
    return int(match.group()) if match else None


def detect(project: Path) -> Stack:
    """Read package.json, framework configs and the CSS entry. Raises PortError for anything unknown."""
    package = project / "package.json"
    if not package.is_file():
        raise PortError(f"no package.json in {project}; the port needs a Next or Vite project")
    if package.stat().st_size > MAX_CONFIG_BYTES:
        raise PortError("package.json is too large to read")
    try:
        data = json.loads(_read(package) or "")
    except json.JSONDecodeError as exc:
        raise PortError(f"package.json is not valid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise PortError("package.json is not an object")
    deps: dict[str, str] = {}
    for key in ("dependencies", "devDependencies"):
        block = data.get(key)
        if isinstance(block, dict):
            deps.update({str(k): str(v) for k, v in block.items()})
    if "next" in deps:
        framework, version = "next", deps["next"]
    elif "vite" in deps or any((project / f"vite.config.{e}").is_file() for e in ("js", "ts", "mjs", "mts")):
        framework, version = "vite", deps.get("vite", "")
    else:
        raise PortError("unknown stack: package.json has neither next nor vite; port it by hand")
    version = version.lstrip("^~>=< ")
    app_dir = next((d for d in ("app", "src/app") if (project / d).is_dir()), None) if framework == "next" else None
    css_entry = next((c for c in CSS_CANDIDATES if (project / c).is_file()), None)
    css_text = (_read(project / css_entry) or "") if css_entry else ""
    tailwind = None
    if "@tailwindcss/postcss" in deps or "@tailwindcss/vite" in deps or _major(deps.get("tailwindcss", "")) == 4 \
            or '@import "tailwindcss"' in css_text or "@import 'tailwindcss'" in css_text or "@theme" in css_text:
        tailwind = 4
    elif "tailwindcss" in deps or any((project / c).is_file() for c in TAILWIND_V3_CONFIGS):
        tailwind = 3
    manager = next((name for lock, name in LOCKFILES if (project / lock).exists()), "npm")
    return Stack(framework, version, tailwind, app_dir, css_entry, manager)


# ---------- tokens and fonts into the project ----------

def _built(run_id: str) -> dict:
    path = cap.run_dir(run_id) / "tokens.json"
    if not path.is_file():
        raise PortError(f"run {run_id} has no tokens.json; run `sekure ui tokens {run_id}` first")
    return json.loads(path.read_text(encoding="utf-8"))


def _number(name: str) -> str:
    return name.rsplit("-", 1)[1]


def _value(group: str, token: dict) -> str:
    if group in ("text", "space", "radius") and not isinstance(token["value"], str):
        return f"{token['value']:g}px"
    return f"{token['value']:g}" if isinstance(token["value"], (int, float)) else str(token["value"])


def _font_files(font: dict) -> list[tuple[int, Path, str]]:
    out = []
    for raw in font.get("files", []):
        path = Path(raw)
        match = re.fullmatch(r".*-(\d{3})\.(woff2|woff|ttf|otf)", path.name)
        if match and path.is_file():
            kind = {"ttf": "truetype", "otf": "opentype"}.get(match.group(2), match.group(2))
            out.append((int(match.group(1)), path, kind))
    return sorted(out)


def _generic(font: dict) -> str:
    value = font["value"]
    return value.split(", ", 1)[1] if font.get("family") and ", " in value else "sans-serif"


MAX_EXISTING_BYTES = 8 * 1024 * 1024


def _differs(target: Path, content: str | bytes) -> bool:
    """True when target exists with other content (or cannot be compared safely)."""
    if not target.exists() and not target.is_symlink():
        return False
    if target.is_symlink() or not target.is_file():
        return True
    try:
        existing = fsutil.read_capped(target, MAX_EXISTING_BYTES)
    except (ValueError, OSError):
        return True
    return existing != (content.encode("utf-8") if isinstance(content, str) else content)


def emit(stack: Stack, run_id: str, project: Path, force: bool = False) -> list[Path]:
    """Write the run's tokens (and fetched fonts with their licences) into <app or src>/sekure/ in the project.
    Files that already exist with other content (edited by hand, or from another run) are not overwritten without
    `force`: they are listed and nothing is written."""
    built = _built(run_id)
    base = project / stack.sekure_dir
    planned: list[tuple[Path, str | bytes]] = []

    def write(rel: str, content: str | bytes) -> None:
        planned.append((base / rel, content))

    root_lines, theme_lines, faces, local_fonts = [], [], [], []
    for group, master_prefix, tw_prefix in TOKEN_ALIASES:
        for token in built.get(group, []):
            number = _number(token["name"])
            root_lines.append(f"  {master_prefix}{number}: {_value(group, token)};")
            if stack.tailwind == 4:
                theme_lines.append(f"  {tw_prefix}{number}: var({master_prefix}{number});")
    for font in built.get("font", []):
        number = _number(font["name"])
        files = _font_files(font)
        family = font.get("family")
        for _, path, _ in files:
            write(f"fonts/{path.name}", path.read_bytes())
        licence = Path(font.get("licence_file", ""))
        if files and licence.is_file():
            write(f"fonts/{licence.name}", licence.read_text(encoding="utf-8"))
        if files and stack.framework == "next":
            root_lines.append(f"  --font-{number}: var(--sekure-font-{number}), {_generic(font)};")
            local_fonts.append((number, family, files))
        else:
            root_lines.append(f"  --font-{number}: {font['value']};")
            faces.extend(f'@font-face {{ font-family: "{family}"; font-style: normal; font-weight: {weight}; '
                         f'font-display: block; src: url("./fonts/{path.name}") format("{kind}"); }}'
                         for weight, path, kind in files)
        if stack.tailwind == 4:
            theme_lines.append(f"  --font-f{number}: var(--font-{number});")
    header = (f"/* Generated by sekure ui port from run {run_id}. Values come from the master's tokens; the master's "
              "CSS can use var(--color-1) etc. unchanged.")
    licences = [f"   {f['name']}: {f['family']} ({f['licence']})" for f in built.get("font", []) if f.get("family")]
    css = "\n".join([header, *licences, "*/", *faces, ":root {", *root_lines, "}"])
    if stack.tailwind == 4:
        css += "\n/* Tailwind v4 utilities: bg-c1, text-t1, p-s1, rounded-r1, leading-l1, font-f1, shadow-sh1. */\n"
        css += "@theme inline {\n" + "\n".join(theme_lines) + "\n}"
    write("theme.css", css + "\n")
    if stack.tailwind == 3:
        extend = {key: {f"{letter}{_number(tok['name'])}": f"var({master}{_number(tok['name'])})"
                        for tok in built.get(group, [])}
                  for group, master, letter, key in (("colors", "--color-", "c", "colors"),
                                                      ("text", "--text-", "t", "fontSize"),
                                                      ("space", "--space-", "s", "spacing"),
                                                      ("radius", "--radius-", "r", "borderRadius"),
                                                      ("leading", "--leading-", "l", "lineHeight"))}
        extend["fontFamily"] = {f"f{_number(f['name'])}": f"var(--font-{_number(f['name'])})"
                                for f in built.get("font", [])}
        write("tailwind.theme.cjs", "// Generated by sekure ui port. Spread into theme.extend in tailwind.config.\n"
              f"module.exports = {json.dumps(extend, indent=2)};\n")
    if local_fonts:
        lines = ['import localFont from "next/font/local";', ""]
        names = []
        for number, family, files in local_fonts:
            src = ",\n".join(f'    {{ path: "./fonts/{path.name}", weight: "{weight}", style: "normal" }}'
                             for weight, path, _ in files)
            lines += [f"// {family}, licence in ./fonts/{fontlib.slug(family)}-LICENSE.txt",
                      f"export const font{number} = localFont({{\n  src: [\n{src}\n  ],\n"
                      f'  variable: "--sekure-font-{number}",\n  display: "block",\n}});', ""]
            names.append(f"font{number}.variable")
        lines.append(f"export const sekureFonts = [{', '.join(names)}].join(\" \");")
        write("fonts.ts", "\n".join(lines) + "\n")
    changed = [target for target, content in planned if _differs(target, content)]
    if changed and not force:
        root = project.resolve()
        names = ", ".join(str(p.resolve().relative_to(root)) if p.resolve().is_relative_to(root) else str(p)
                          for p in changed)
        raise PortError(f"{len(changed)} file(s) already exist with other content: {names}. Nothing was written; "
                        "rerun with --force to overwrite them")
    for target, content in planned:
        fsutil.safe_write(target, content, root=project)
    return [target for target, _ in planned]


# ---------- serving the project ----------

BUILD_TIMEOUT = 600.0
READY_TIMEOUT = 120.0
STOP_TIMEOUT = 3.0     # SIGTERM, then SIGKILL for whatever is left
LOCAL_URL = re.compile(r"https?://(127\.0\.0\.1|localhost)(:\d{1,5})?(/[A-Za-z0-9/_.\-]*)?")
ROUTE = re.compile(r"/[A-Za-z0-9/_\-]{0,120}")


def free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def commands(stack: Stack, project: Path, port_number: int) -> tuple[list[str], list[str]]:
    """argv for a production build and for serving it on 127.0.0.1 (no shell; the project's own CLI)."""
    project = project.resolve()
    tool = project / "node_modules" / ".bin" / stack.framework
    if not tool.is_file():
        raise PortError(f"{tool.relative_to(project)} is missing; install the project's dependencies first")
    if stack.framework == "next":
        return [str(tool), "build"], [str(tool), "start", "-H", "127.0.0.1", "-p", str(port_number)]
    return [str(tool), "build"], [str(tool), "preview", "--host", "127.0.0.1", "--port", str(port_number),
                                  "--strictPort"]


def _group_alive(pgid: int) -> bool:
    import os

    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:   # a reused group id owned by someone else: not ours any more
        return False


def stop_group(proc, grace: float = STOP_TIMEOUT) -> None:
    """SIGTERM the process's whole group, SIGKILL whatever is left after `grace` seconds. Safe to call twice and
    after the leader has exited (its children may still run in the group)."""
    import contextlib
    import os
    import signal
    import time

    if proc is None:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        proc.poll()   # reap the leader, so a zombie does not keep the group "alive"
        if not _group_alive(proc.pid):
            break
        time.sleep(0.05)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(Exception):
        proc.wait(timeout=grace)


class Server:
    """Build the project, start it on a free local port, and always stop the whole process group: on errors in
    __enter__ (any exception, including KeyboardInterrupt), on SIGTERM to this process, and at interpreter exit."""

    def __init__(self, stack: Stack, project: Path, log: Path, build: bool = True, env: dict | None = None):
        self.stack, self.project, self.log, self.build = stack, project.resolve(), log, build
        self.env = env
        self.proc = None
        self.builder = None
        self.url = ""
        self._old_sigterm = None

    def __enter__(self) -> str:
        try:
            self._watch_signals()
            return self._start()
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def _watch_signals(self) -> None:
        import atexit
        import signal
        import threading

        atexit.register(self._cleanup)
        if threading.current_thread() is threading.main_thread():
            def terminated(signum, frame):
                raise SystemExit(128 + signum)   # unwinds through __exit__, which stops the group

            self._old_sigterm = signal.signal(signal.SIGTERM, terminated)

    def _start(self) -> str:
        import http.client
        import os
        import subprocess
        import time
        import urllib.error
        import urllib.request

        number = free_port()
        build, serve = commands(self.stack, self.project, number)
        env = {**(os.environ if self.env is None else self.env), "NEXT_TELEMETRY_DISABLED": "1", "BROWSER": "none"}
        self.log.parent.mkdir(parents=True, exist_ok=True)
        if self.build:
            with self.log.open("w", encoding="utf-8") as out:
                self.builder = subprocess.Popen(build, cwd=self.project, env=env, stdout=out,
                                                stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = self.builder.wait(timeout=BUILD_TIMEOUT)
                except subprocess.TimeoutExpired as exc:
                    raise PortError(f"build took longer than {BUILD_TIMEOUT:.0f}s; see {self.log}") from exc
                finally:
                    stop_group(self.builder, grace=3.0)   # build workers may outlive the build command
                    self.builder = None
            if code != 0:
                raise PortError(f"build failed (exit {code}); see {self.log}")
        with self.log.open("a", encoding="utf-8") as out:
            self.proc = subprocess.Popen(serve, cwd=self.project, env=env, stdout=out, stderr=subprocess.STDOUT,
                                         start_new_session=True)
        self.url = f"http://127.0.0.1:{number}"
        deadline = time.monotonic() + READY_TIMEOUT
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise PortError(f"server exited early (exit {self.proc.returncode}); see {self.log}")
            try:
                urllib.request.urlopen(self.url + "/", timeout=2).close()  # noqa: S310 - our own local server
                return self.url
            except urllib.error.HTTPError:
                return self.url   # it answers; the page itself may 404
            except http.client.HTTPException as exc:
                raise PortError(f"the server's answer is not a valid HTTP response ({type(exc).__name__}); "
                                f"see {self.log}") from exc
            except (urllib.error.URLError, OSError):
                time.sleep(0.25)
        raise PortError(f"server did not answer within {READY_TIMEOUT:.0f}s; see {self.log}")

    def _cleanup(self) -> None:
        stop_group(self.builder, grace=3.0)
        self.builder = None
        stop_group(self.proc, grace=3.0)

    def __exit__(self, *exc) -> None:
        import atexit
        import signal

        self._cleanup()
        atexit.unregister(self._cleanup)
        if self._old_sigterm is not None:
            signal.signal(signal.SIGTERM, self._old_sigterm)
            self._old_sigterm = None
