"""Find package installs in a Bash command: which tool, which package names, and how sure the parse is.

Pure and linear: the shell is parsed by `shellparse` under its token budget, every word is classified once, and the
regexes have no adjacent unbounded quantifiers. A wrong parse must never produce a false deny, so any option this
module does not know (with its value arity) makes the request non-confident, and every spec that is not a plain
registry name (path, URL, git, alias to something else, shell expansion) is reported as unverifiable instead.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field, replace
from typing import Iterable, Iterator, Mapping

from . import shellparse

MAX_NAMES = 16  # lookups one command may make within the 1.5 s budget
MAX_DESCRIBED = 8  # unverifiable specs listed by name; the rest are counted
SPEC_DISPLAY = 80


@dataclass(frozen=True)
class Options:
    """One tool's command-line options, from its own help (see the comments at each table)."""

    valued: frozenset[str]  # long options that take a value (`--opt v` or `--opt=v`)
    flags: frozenset[str]  # long options that take none
    short_valued: str = ""
    short_flags: str = ""
    aliases: Mapping[str, str] = field(default_factory=dict)  # short letter -> long name, for the registry checks
    dirs: frozenset[str] = frozenset()  # options that run the tool in another directory (other config files apply)
    unverifiable: frozenset[str] = frozenset()  # options whose value names packages we cannot check (-r, -e, -c)
    renames: Mapping[str, str] = field(default_factory=dict)  # long shorthands recorded under their real name
    npm_style: bool = False  # nopt rules: --no-<x> is a flag, a flag may be followed by true/false
    specs: frozenset[str] = frozenset()  # options whose value is another package to check (`uv tool install --with`)
    opaque: frozenset[str] = frozenset()  # options that change what runs in ways we cannot see (`--pip-args`)


@dataclass(frozen=True)
class InstallRequest:
    ecosystem: str  # "npm" | "pypi"
    tool: str  # npm, pnpm, yarn, bun, pip, uv, poetry
    names: tuple[str, ...]  # registry names to look up (PyPI names normalized)
    unverifiable: tuple[str, ...]  # specs that cannot be checked, as written (truncated)
    doubt: str = ""  # why a 404 must not deny: unknown option, directory change, ...
    options: tuple[tuple[str, str], ...] = ()  # (long option name, value) for the registry checks
    assignments: tuple[tuple[str, str], ...] = ()  # VAR=value set by the command line itself
    program: str = ""  # the command word as written (a venv's pip has its own pip.conf)

    @property
    def confident(self) -> bool:
        return not self.doubt


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


# npm 11.19: every config key with its type, from npm's own definitions (@npmcli/config). Keys whose type is only
# Boolean, or [null, Boolean], are flags; String/Number/Date/Array keys take a value. `browser` ([null, Boolean,
# String]) and `color` (["always", Boolean]) take a value only sometimes, so they are left out (unknown).
_NPM_VALUED = _set("""
    _auth access allow-directory allow-file allow-git allow-remote allow-scripts also audit-level auth-type before ca
    cache cache-max cache-min cafile call cert cidr cpu depth diff diff-dst-prefix diff-src-prefix diff-unified editor
    expect-result-count expires fetch-retries fetch-retry-factor fetch-retry-maxtimeout fetch-retry-mintimeout
    fetch-timeout git globalconfig heading https-proxy include init-author-email init-author-name init-author-url
    init-license init-module init-type init-version init.author.email init.author.name init.author.url init.license
    init.module init.version install-strategy key libc local-address location lockfile-version loglevel logs-dir
    logs-max name maxsockets message min-release-age min-release-age-exclude node-gyp node-options noproxy omit only
    orgs os otp package pack-destination packages prefix preid provenance-file proxy registry replace-registry-host
    save-prefix sbom-format sbom-type scope scopes packages-and-scopes-permission orgs-permission password
    token-description script-shell searchexclude searchlimit searchopts searchstaleness shell tag tag-version-prefix
    umask user-agent userconfig viewer which workspace
    reg enjoy-by
""")
_NPM_FLAGS = _set("""
    all allow-same-version audit bin-links bypass-2fa commit-hooks dangerously-allow-all-scripts description dev
    diff-ignore-all-space diff-name-only diff-no-prefix diff-text dry-run engine-strict force foreground-scripts
    format-package-lock fund git-tag-version global global-style if-present ignore-scripts include-staged
    include-workspace-root include-attestations init-private install-links json legacy-bundling legacy-peer-deps link
    long offline omit-lockfile-registry-resolved package-lock package-lock-only parseable allow-scripts-pending
    allow-scripts-pin prefer-dedupe prefer-offline prefer-online progress provenance read-only rebuild-bundle save
    save-bundle save-dev save-exact save-optional save-peer save-prod packages-all shrinkwrap sign-git-commit
    sign-git-tag strict-peer-deps strict-allow-scripts strict-ssl timing unicode update-notifier usage version versions
    workspaces-update
    expect-results optional production workspaces yes
    dd ddd quiet silent verbose local porcelain readonly iwr ws desc help
""")
NPM = Options(
    _NPM_VALUED, _NPM_FLAGS,
    short_valued="cLmCw", short_flags="afglpSBDEOPynsdqvhH?",
    aliases={"C": "prefix", "w": "workspace", "L": "location", "m": "message", "c": "call", "g": "global"},
    dirs=_set("prefix"), renames={"reg": "registry", "enjoy-by": "before"}, npm_style=True,
)

# pnpm 11.3: `pnpm add --help` and `pnpm install --help`. Options shown without a value placeholder whose
# meaning implies one (--global-dir, --allow-build) are ambiguous and left out.
PNPM = Options(
    _set("""
        dir filter filter-prod loglevel registry store-dir virtual-store-dir modules-dir lockfile-dir hoist-pattern
        public-hoist-pattern child-concurrency network-concurrency changed-files-ignore-pattern test-pattern
        trust-policy trust-policy-exclude trust-policy-ignore-after save-catalog-name package-import-method reporter
    """),
    _set("""
        color no-color save-exact no-save-exact save-workspace-protocol no-save-workspace-protocol aggregate-output
        config global help ignore-scripts offline prefer-offline recursive save-catalog save-dev save-optional
        save-peer save-prod stream use-stderr workspace workspace-root yes frozen-lockfile no-frozen-lockfile
        verify-store-integrity no-verify-store-integrity dev fix-lockfile force ignore-pnpmfile ignore-workspace
        lockfile-only merge-git-branch-lockfiles no-hoist no-lockfile no-optional no-runtime optimistic-repeat-install
        prefer-frozen-lockfile prod resolution-only shamefully-hoist side-effects-cache side-effects-cache-readonly
        strict-peer-dependencies trust-lockfile silent fail-if-no-match
    """),
    short_valued="CF", short_flags="eghrdopwyDPs", aliases={"C": "dir", "F": "filter"}, dirs=_set("dir"),
)

# yarn is not installed here: classic (1.22) and berry (4.x) `yarn add` options and global flags, from their docs.
YARN = Options(
    _set("""
        cwd registry modules-folder cache-folder global-folder link-folder preferred-cache-folder mutex
        network-timeout network-concurrency use-yarnrc https-proxy proxy otp mode
    """),
    _set("""
        dev peer optional exact tilde caret fixed ignore-workspace-root-check audit no-audit interactive prefer-dev
        cached verbose offline prefer-offline strict-semver json ignore-scripts har ignore-platform ignore-engines
        ignore-optional force skip-integrity-check check-files no-bin-links flat prod production no-lockfile
        pure-lockfile frozen-lockfile update-checksums link-duplicates no-progress non-interactive no-default-rc
        no-node-version-check silent help version
    """),
    short_flags="DPOETWFCishv", dirs=_set("cwd"),
)

# bun 1.3: `bun add --help` and `bun install --help`.
BUN = Options(
    _set("""
        config ca cafile cache-dir cwd backend registry concurrent-scripts network-concurrency omit linker
        minimum-release-age cpu os filter
    """),
    _set("""
        yarn production no-save save dry-run frozen-lockfile force no-cache silent quiet verbose no-progress no-summary
        no-verify ignore-scripts trust global save-text-lockfile lockfile-only help dev optional peer exact analyze
        only-missing
    """),
    short_valued="c", short_flags="ypfghdEa", aliases={"c": "config", "a": "analyze"}, dirs=_set("cwd"),
)

# pip 26.2: `pip install --help` (install options plus the general options pip accepts anywhere).
PIP = Options(
    _set("""
        requirement constraint build-constraint requirements-from-script group editable target platform python-version
        implementation abi root prefix src upgrade-strategy config-settings progress-bar root-user-action report
        all-releases only-final no-binary only-binary index-url extra-index-url refresh-package find-links
        uploaded-prior-to python log keyring-provider proxy retries timeout exists-action trusted-host cert
        client-cert cache-dir use-feature use-deprecated resume-retries
    """),
    _set("""
        no-deps only-deps dry-run user upgrade force-reinstall ignore-installed ignore-requires-python
        no-build-isolation check-build-dependencies break-system-packages compile no-compile
        no-warn-script-location no-warn-conflicts require-hashes no-require-hashes no-clean pre prefer-binary no-index
        help debug isolated require-virtualenv verbose version quiet no-input no-proxy-env no-cache-dir
        disable-pip-version-check no-color
    """),
    short_valued="rcetiCf", short_flags="UIhvVq",
    aliases={"r": "requirement", "c": "constraint", "e": "editable", "t": "target", "i": "index-url",
             "C": "config-settings", "f": "find-links"},
    unverifiable=_set("requirement constraint editable"),
)

_UV_COMMON_VALUED = """
    index default-index index-url extra-index-url find-links index-strategy keyring-provider upgrade-package
    upgrade-group resolution prerelease prerelease-package fork-strategy exclude-newer exclude-newer-package
    no-sources-package reinstall-package link-mode config-setting config-settings-package no-build-isolation-package
    cache-dir refresh-package python color allow-insecure-host directory project config-file
"""
_UV_COMMON_FLAGS = """
    no-index upgrade no-sources reinstall compile-bytecode no-build-isolation require-build-hashes
    no-require-build-hashes no-cache refresh managed-python no-managed-python no-python-downloads quiet verbose
    system-certs offline no-progress no-config help
"""
_UV_ALIASES = {"i": "index-url", "f": "find-links", "P": "upgrade-package", "C": "config-setting", "p": "python"}

# uv 0.13: `uv --help` (global options, accepted before the subcommand).
UV_GLOBAL = Options(
    _set("cache-dir color allow-insecure-host directory project config-file"),
    _set("no-cache managed-python no-managed-python no-python-downloads quiet verbose system-certs offline "
         "no-progress no-config help version"),
    short_flags="nqvhV", dirs=_set("directory project"),
)
# uv 0.13: `uv add --help`.
UV_ADD = Options(
    _set(_UV_COMMON_VALUED + """
        requirements constraints marker optional group bounds rev tag branch extra package script no-install-package
        no-build-package no-binary-package
    """),
    _set(_UV_COMMON_FLAGS + """
        dev editable raw lfs no-sync locked frozen active workspace no-workspace no-install-project
        no-install-workspace no-install-local no-build no-binary
    """),
    short_valued="rcmPCpif", short_flags="Unqvh",
    aliases={**_UV_ALIASES, "r": "requirements", "c": "constraints", "m": "marker"},
    dirs=_set("directory project"), unverifiable=_set("requirements constraints"),
)
# uv 0.13: `uv pip install --help`.
UV_PIP = Options(
    _set(_UV_COMMON_VALUED + """
        requirements editable no-editable-package constraints overrides excludes build-constraints extra cert group
        target prefix no-binary only-binary python-version python-platform output-format torch-backend
    """),
    _set(_UV_COMMON_FLAGS + """
        no-editable all-extras no-deps require-hashes no-verify-hashes system break-system-packages
        no-break-system-packages no-build exact strict dry-run check user
    """),
    short_valued="recbtPCpif", short_flags="Unqvh",
    aliases={**_UV_ALIASES, "r": "requirements", "e": "editable", "c": "constraints", "b": "build-constraints",
             "t": "target"},
    dirs=_set("directory project"), unverifiable=_set("requirements editable constraints"),
)

# poetry 2.1: `poetry add --help` (the global options are listed there too, including -v|vv|vvv).
POETRY = Options(
    _set("group extras optional python platform markers source project directory"),
    _set("dev editable allow-prereleases dry-run lock help quiet version ansi no-ansi no-interaction no-plugins "
         "no-cache verbose"),
    short_valued="GEPC", short_flags="DehqVnv",
    aliases={"G": "group", "E": "extras", "P": "project", "C": "directory"}, dirs=_set("project directory"),
)

# uv 0.13: `uv tool install --help`.
UV_TOOL = Options(
    _set(_UV_COMMON_VALUED + """
        with with-requirements with-editable with-executables-from constraints overrides excludes build-constraints
        python-platform torch-backend no-build-package no-binary-package
    """),
    _set(_UV_COMMON_FLAGS + "editable force lfs no-build no-binary"),
    short_valued="wcbPCpif", short_flags="eUnqvh",
    aliases={**_UV_ALIASES, "w": "with", "c": "constraints", "b": "build-constraints", "e": "editable"},
    dirs=_set("directory project"), unverifiable=_set("with-requirements with-editable"),
    specs=_set("with with-executables-from"),
)

# pipx 1.19: `pipx install --help`.
PIPX = Options(
    _set("include-resources-from upgrade-strategy suffix python fetch-python preinstall app lock index-url pip-args "
         "cooldown backend output"),
    _set("help quiet verbose skip-maintenance global include-deps force upgrade fetch-missing-python "
         "system-site-packages editable"),
    short_valued="i", short_flags="hqvfUe", aliases={"i": "index-url", "e": "editable"},
    unverifiable=_set("lock"), specs=_set("preinstall"), opaque=_set("pip-args"),
)

# ----- runners: the command they run is parsed as usual -----

# uv 0.13: `uv run --help`.
UV_RUN = Options(
    _set(_UV_COMMON_VALUED + """
        extra no-extra group no-group only-group no-editable-package env-file with with-editable with-requirements
        package python-platform no-build-package no-binary-package
    """),
    _set(_UV_COMMON_FLAGS + """
        all-extras no-dev only-dev no-default-groups all-groups module no-editable exact no-env-file isolated active
        no-sync locked frozen script gui-script all-packages no-project no-build no-binary
    """),
    short_valued="wPCpif", short_flags="msUnqvh",
    aliases={**_UV_ALIASES, "w": "with", "m": "module", "s": "script"},
    dirs=_set("directory project"), opaque=_set("env-file"),
)

# npm 11: `npm exec --help` (npx takes the same options).
NPM_EXEC = Options(
    _set("package call workspace allow-scripts"),
    _set("yes no workspaces include-workspace-root strict-allow-scripts dangerously-allow-all-scripts"),
    short_valued="cwp", short_flags="y", aliases={"c": "call", "w": "workspace", "p": "package", "y": "yes"},
    dirs=_set("workspace workspaces include-workspace-root"), opaque=_set("package"), npm_style=True,
)

# pnpm 11: `pnpm help exec` (accepted before `exec` too: `pnpm -r exec`).
PNPM_EXEC = Options(
    _set("dir loglevel resume-from filter filter-prod changed-files-ignore-pattern test-pattern"),
    _set("color no-color aggregate-output help no-reporter-hide-prefix parallel recursive report-summary shell-mode "
         "stream use-stderr workspace-root yes fail-if-no-match"),
    short_valued="CF", short_flags="hrcwy",
    aliases={"C": "dir", "F": "filter", "r": "recursive", "c": "shell-mode", "w": "workspace-root"},
    dirs=_set("dir recursive workspace-root filter filter-prod"),
)

# pipenv 2026.12: `pipenv --help` and `pipenv run --help`.
PIPENV = Options(
    _set("pypi-mirror python"),
    _set("help version where venv py envs rm bare man support verbose quiet clear site-packages no-site-packages "
         "system"),
    short_flags="hvq",
)

OPTIONS: dict[str, Options] = {
    "npm": NPM, "pnpm": PNPM, "yarn": YARN, "bun": BUN, "pip": PIP, "uv": UV_ADD, "uv-pip": UV_PIP,
    "uv-global": UV_GLOBAL, "poetry": POETRY, "uv-tool": UV_TOOL, "pipx": PIPX, "uv-run": UV_RUN,
    "npm-exec": NPM_EXEC, "pnpm-exec": PNPM_EXEC, "pipenv": PIPENV,
}

# npm 11 `lib/utils/cmd-list.js`: install and install-test with their aliases (ci and install-ci-test take no names).
_NPM_INSTALL = _set("install i in ins inst insta instal isnt isnta isntal isntall add install-test it")
_RUNNER_DEPTH = 4  # runners around one command: `uv run poetry run npx npm i x`
_BOOL_WORDS = frozenset({"true", "false", "null"})
_PIP_TOOL = re.compile(r"pip(?:3(?:\.[0-9]{1,2})?)?")
_PYTHON_TOOL = re.compile(r"python(?:3(?:\.[0-9]{1,2})?)?")
_PYTHON_FLAGS = frozenset("bBdEhiIOPqsSuvVxR")
_NPM_NAME = re.compile(r"(?:@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*")
_PYPI_HEAD = re.compile(r"[A-Za-z0-9._-]+")
_PYPI_EXTRAS = re.compile(r"[A-Za-z0-9._,\s-]*")
_PYPI_VERSION = re.compile(r"[A-Za-z0-9<>=!~.,*+ ()_-]*")
_SHELL = frozenset("$`\\{}\x00")  # expansions the hook cannot resolve; globs fail the name patterns instead
_LOCAL_PREFIXES = (".", "/", "~", "file:", "link:", "workspace:", "portal:", "patch:")
_REMOTE_PREFIXES = ("git+", "git:", "git://", "http:", "https:", "github:", "gitlab:", "bitbucket:", "gist:", "jsr:",
                    "ssh:", "npm:", "catalog:")
_ARCHIVES = (".tgz", ".tar.gz", ".tar", ".whl", ".zip", ".tar.bz2", ".tar.xz", ".egg")
_VCS = ("git+", "hg+", "svn+", "bzr+")


def normalize_pypi(name: str) -> str:
    """PEP 503 normalized form (the simple API path)."""
    return re.sub(r"[-_.]+", "-", name).lower()


# ---------- options ----------

@dataclass
class _Scan:
    positionals: list[str] = field(default_factory=list)
    options: list[tuple[str, str]] = field(default_factory=list)
    unverifiable: list[str] = field(default_factory=list)
    doubt: str = ""
    end: int = 0

    def doubt_once(self, reason: str) -> None:
        self.doubt = self.doubt or reason


def _record(scan: _Scan, opts: Options, name: str, value: str, written: str) -> None:
    name = opts.renames.get(name, name)
    scan.options.append((name, value))
    if name in opts.dirs:
        scan.doubt_once(f"`{written}` runs it in another directory")
    if name in opts.unverifiable:
        scan.unverifiable.append(f"{written} {value}".strip())
    if name in opts.opaque:
        scan.doubt_once(f"`{written}` changes what runs in a way that cannot be checked")


def _long(scan: _Scan, opts: Options, args: list[str], i: int) -> int:
    """Handle args[i] (a --long option); returns the index after it and its value."""
    word = args[i]
    name, eq, value = word[2:].partition("=")
    i += 1
    valued = name in opts.valued or (opts.npm_style and name.startswith("@") and name.endswith(":registry"))
    flag = name in opts.flags or (opts.npm_style and name.startswith("no-") and len(name) > 3)
    if valued:
        if not eq and i < len(args):
            nxt = args[i]
            if opts.npm_style and nxt.startswith("-") and len(nxt) > 1:
                scan.doubt_once(f"`--{name}` is followed by an option, not a value")
            else:
                value = nxt
                i += 1
        _record(scan, opts, name, value, f"--{name}")
    elif flag:
        _record(scan, opts, name, value, f"--{name}")
        if opts.npm_style and not eq and i < len(args) and args[i] in _BOOL_WORDS:
            i += 1
    else:
        scan.doubt_once(f"unknown option `--{name}`")
    return i


def _short(scan: _Scan, opts: Options, args: list[str], i: int) -> int:
    cluster = args[i][1:]
    i += 1
    if opts.npm_style:
        key, eq, value = cluster.partition("=")
        if len(key) > 1 and (key in opts.valued or key in opts.flags):  # npm's multi-letter shorthands (-ddd, -reg)
            return i - 1 + _long(scan, opts, ["--" + cluster] + args[i:i + 1], 0)
        if eq and len(key) == 1:
            cluster = key
            if key in opts.short_valued:
                _record(scan, opts, opts.aliases.get(key, key), value, f"-{key}")
                return i
    for pos, letter in enumerate(cluster):
        if letter in opts.short_valued:
            rest = cluster[pos + 1:]
            if rest and opts.npm_style:
                scan.doubt_once(f"`-{cluster}` mixes a value option into a group")
                return i
            if not rest and i < len(args):
                rest = args[i]
                i += 1
            _record(scan, opts, opts.aliases.get(letter, letter), rest, f"-{letter}")
            return i
        if letter in opts.short_flags:
            _record(scan, opts, opts.aliases.get(letter, letter), "", f"-{letter}")
            continue
        scan.doubt_once(f"unknown option `-{letter}`")
        return i
    return i


def _scan(args: list[str], opts: Options, scan: _Scan | None = None, stop: int | None = None) -> _Scan:
    """Options and positionals in order. With `stop`, returns after that many positionals (`end` = next index)."""
    scan = scan or _Scan()
    i, found = 0, 0
    while i < len(args):
        word = args[i]
        if word == "--":
            if stop is None:
                scan.positionals.extend(args[i + 1:])
                i = len(args)
            break
        if word.startswith("--"):
            i = _long(scan, opts, args, i)
        elif word.startswith("-") and len(word) > 1:
            i = _short(scan, opts, args, i)
        else:
            scan.positionals.append(word)
            i += 1
            found += 1
            if stop is not None and found >= stop:
                break
    scan.end = i
    return scan


# ---------- specs ----------

def _display(spec: str) -> str:
    text = spec.replace(shellparse.SUB, "$(…)")
    return text if len(text) <= SPEC_DISPLAY else text[:SPEC_DISPLAY - 1] + "…"


def npm_name(spec: str) -> str | None:
    """The registry name a spec installs, or None when it is not a plain registry name (path, URL, git, ...)."""
    if not spec or len(spec) > 512 or any(c in _SHELL for c in spec) or spec.startswith(_LOCAL_PREFIXES):
        return None
    lower = spec.lower()
    if lower.startswith(_REMOTE_PREFIXES) or lower.endswith(_ARCHIVES):
        return None
    at = spec.find("@", 1) if spec.startswith("@") else spec.find("@")
    name, version = (spec[:at], spec[at + 1:]) if at > 0 else (spec, "")
    if version.startswith("npm:"):  # alias: x@npm:real[@range] installs `real`
        real = version[4:]
        return npm_name(real) if not real.startswith("npm:") else None
    if ":" in version or "/" in version or "#" in version:
        return None
    if len(name) > 214 or not _NPM_NAME.fullmatch(name):
        return None
    return name


def pypi_name(spec: str) -> str | None:
    """The normalized PyPI name of a PEP 508 requirement, or None for URLs, VCS, paths and archives."""
    if not spec or len(spec) > 512 or any(c in _SHELL for c in spec):
        return None
    lower = spec.lower()
    if "://" in spec or lower.startswith(_VCS) or "/" in spec or "\\" in spec or spec.startswith((".", "~", "@")) \
            or lower.endswith(_ARCHIVES):
        return None
    head = _PYPI_HEAD.match(spec)
    if not head:
        return None
    name = head.group()
    if not (name[0].isalnum() and name[-1].isalnum() and name.isascii()):
        return None
    rest = spec[head.end():].lstrip()
    if rest.startswith("["):
        close = rest.find("]")
        if close < 0 or not _PYPI_EXTRAS.fullmatch(rest[1:close]):
            return None
        rest = rest[close + 1:].lstrip()
    rest = rest.partition(";")[0].strip()
    if rest and (rest[0] not in "<>=!~(" or not _PYPI_VERSION.fullmatch(rest)):
        return None
    return normalize_pypi(name)


def poetry_name(spec: str) -> str | None:
    """Poetry adds `name@constraint` (`requests@^2.31`, `black@latest`) on top of PEP 508."""
    name, at, version = spec.partition("@")
    if at and name:
        if "/" in version or ":" in version or not version or any(c in _SHELL for c in version):
            return None
        return pypi_name(name)
    return pypi_name(spec)


def _classify(ecosystem: str, tool: str, specs: list[str]) -> tuple[list[str], list[str]]:
    names: list[str] = []
    bad: list[str] = []
    resolve = npm_name if ecosystem == "npm" else poetry_name if tool == "poetry" else pypi_name
    previous_ok = False
    for spec in specs:
        if ecosystem == "pypi" and spec.startswith("@") and previous_ok:
            bad.append(names.pop())  # `name @ url`, split by the shell: the name is a direct reference too
        name = resolve(spec)
        previous_ok = name is not None
        if name is None:
            bad.append(spec)
        else:
            names.append(name)
    return names, bad


# ---------- tools ----------

def _npm_family(tool: str, args: list[str]) -> tuple[_Scan, list[str]] | None:
    opts = {"npm": NPM, "pnpm": PNPM, "yarn": YARN, "bun": BUN}[tool]
    scan = _scan(args, opts, stop=1)
    if not scan.positionals:
        return None
    sub = scan.positionals[0]
    rest = args[scan.end:]
    if tool == "yarn" and sub in ("global", "workspace"):
        need = 1 if sub == "global" else 2  # yarn global add x / yarn workspace <name> add x
        _scan(rest, opts, scan, stop=need)
        if len(scan.positionals) < need + 1 or scan.positionals[-1] != "add":
            return None
        rest = rest[scan.end:]
    elif not (tool == "npm" and sub in _NPM_INSTALL or tool == "pnpm" and sub in ("add", "install", "i")
              or tool == "yarn" and sub == "add" or tool == "bun" and sub in ("add", "a", "install", "i")):
        return None
    head = len(scan.positionals)
    _scan(rest, opts, scan)
    specs = scan.positionals[head:]
    if tool == "bun" and specs and any(name == "analyze" for name, _ in scan.options):
        scan.unverifiable.append(" ".join(["--analyze", *specs]))  # source files whose imports get installed
        specs = []
    return scan, specs


def _python_pip_args(args: list[str]) -> list[str] | None:
    """The arguments after `python -m pip`, or None when this python runs something else."""
    i = 0
    while i < len(args):
        word = args[i]
        if not word.startswith("-") or len(word) < 2 or word.startswith("--"):
            return None
        letters = word[1:]
        for pos, letter in enumerate(letters):
            if letter == "m":
                module = letters[pos + 1:] or (args[i + 1] if i + 1 < len(args) else "")
                start = i + 1 if letters[pos + 1:] else i + 2
                return args[start:] if module == "pip" else None
            if letter in "WX":
                i += 0 if letters[pos + 1:] else 1
                break
            if letter not in _PYTHON_FLAGS:
                return None
        i += 1
    return None


def _pip(args: list[str], opts: Options, scan: _Scan | None = None) -> tuple[_Scan, list[str]] | None:
    scan = _scan(args, opts, scan, stop=1)
    if scan.positionals[-1:] != ["install"]:
        return None
    head = len(scan.positionals)
    _scan(args[scan.end:], opts, scan)
    return scan, scan.positionals[head:]


def _uv(args: list[str]) -> tuple[_Scan, list[str]] | None:
    scan = _scan(args, UV_GLOBAL, stop=1)
    if scan.positionals == ["add"]:
        _scan(args[scan.end:], UV_ADD, scan)
        return scan, scan.positionals[1:]
    if scan.positionals == ["pip"]:
        return _pip(args[scan.end:], UV_PIP, scan)
    if scan.positionals == ["tool"]:
        rest = args[scan.end:]
        _scan(rest, UV_TOOL, scan, stop=1)
        if scan.positionals == ["tool", "install"]:
            _scan(rest[scan.end:], UV_TOOL, scan)
            return scan, _editable(scan, scan.positionals[2:]) + _spec_values(scan, UV_TOOL)
    return None


def _spec_values(scan: _Scan, opts: Options) -> list[str]:
    """Packages named by option values (`--with a,b`, `--preinstall x`)."""
    return [part for name, value in scan.options if name in opts.specs for part in value.split(",") if part]


def _pipx(args: list[str]) -> tuple[_Scan, list[str]] | None:
    scan = _scan(args, PIPX, stop=1)
    if scan.positionals != ["install"]:
        return None
    _scan(args[scan.end:], PIPX, scan)
    return scan, _editable(scan, scan.positionals[1:]) + _spec_values(scan, PIPX)


def _editable(scan: _Scan, specs: list[str]) -> list[str]:
    """With --editable the positionals are projects to build, not registry names: unverifiable."""
    if specs and any(name == "editable" for name, _ in scan.options):
        scan.unverifiable.extend(f"-e {spec}" for spec in specs)
        return []
    return specs


def _poetry(args: list[str]) -> tuple[_Scan, list[str]] | None:
    scan = _scan(args, POETRY, stop=1)
    if scan.positionals != ["add"]:
        return None
    _scan(args[scan.end:], POETRY, scan)
    return scan, scan.positionals[1:]


def _after(args: list[str], opts: Options, scan: _Scan) -> tuple[list[str], bool]:
    """The command a runner runs, and whether a `--` came before it: the runner's options (scanned into `scan`)
    end at the first word or at `--`."""
    head = len(scan.positionals)
    _scan(args, opts, scan, stop=1)
    if len(scan.positionals) > head:
        return args[scan.end - 1:], False
    return args[scan.end + 1:], True


# tool -> (verbs, options before the verb, options after it). npm's `x` is its alias for exec (`cmd-list.js`).
_RUNNER_VERB = {"uv": ({"run"}, UV_GLOBAL, UV_RUN), "poetry": ({"run"}, POETRY, POETRY),
                "pipenv": ({"run"}, PIPENV, PIPENV), "npm": ({"exec", "x"}, NPM, NPM_EXEC),
                "pnpm": ({"exec"}, PNPM_EXEC, PNPM_EXEC)}
UV_RUN_MARK = ("runner", "uv run")  # recorded on installs run by `uv run`, which also loads $UV_ENV_FILE
_COREPACK_TOOL = re.compile(r"(npm|pnpm|yarn)(?:@[^/\s]*)?")


_VERSIONED = re.compile(r"((?:@[^/@\s]+/)?[^@/\s]+)@[^/\s]*")  # npm@10, @scope/tool@latest


def _runner(argv: list[str]) -> tuple[list[str], str | None, _Scan] | None:
    """(the command run, or the shell string run instead, and the runner's own scan) when argv is a runner
    (`uv run`, `npx --no --`, `npm exec -c '...'`, `corepack pnpm`), else None."""
    tool, args, scan = shellparse.name(argv), argv[1:], _Scan()
    code = None
    if tool in _RUNNER_VERB:
        verbs, outer, inner = _RUNNER_VERB[tool]
        _scan(args, outer, scan, stop=1)
        if len(scan.positionals) != 1 or scan.positionals[0] not in verbs:
            return None
        command, dashed = _after(args[scan.end:], inner, scan)
        if tool == "pipenv":
            scan.doubt_once("`pipenv run` loads the project's .env, which can set the index")
        if tool == "uv":
            scan.options.append(UV_RUN_MARK)
            if command and any(name == "module" for name, _ in scan.options):
                command = ["python", "-m", *command]
            if command and "/" not in command[0]:
                command = [".venv/bin/" + command[0], *command[1:]]  # uv runs the project venv's tools
        if tool == "pnpm" and any(name == "shell-mode" for name, _ in scan.options):
            code, command = " ".join(command), []
    elif tool == "npx":
        command, dashed = _after(args, NPM_EXEC, scan)
    elif tool == "corepack" and args and _COREPACK_TOOL.fullmatch(args[0]):
        command = [_COREPACK_TOOL.fullmatch(args[0]).group(1), *args[1:]]
    else:
        return None
    if tool in ("npm", "npx"):
        calls = [value for name, value in scan.options if name == "call"]
        if calls:
            code, command = calls[-1], []
        elif command:
            if _VERSIONED.fullmatch(command[0]):
                command = [_VERSIONED.fullmatch(command[0]).group(1), *command[1:]]  # `npx npm@10 i x` runs npm
            if not dashed and "--" in command:  # nopt drops the first `--` (`npm exec npm@latest -- i x`)
                command.remove("--")
    return command, code, scan


def _install(argv: list[str], fed: bool) -> InstallRequest | None:
    tool = shellparse.name(argv)
    args = argv[1:]
    found: tuple[_Scan, list[str]] | None = None
    ecosystem = "pypi"
    if tool in ("npm", "pnpm", "yarn", "bun"):
        ecosystem, found = "npm", _npm_family(tool, args)
    elif _PIP_TOOL.fullmatch(tool):
        tool, found = "pip", _pip(args, PIP)
    elif _PYTHON_TOOL.fullmatch(tool):
        pip_args = _python_pip_args(args)
        tool, found = "pip", (_pip(pip_args, PIP) if pip_args is not None else None)
    elif tool == "uv":
        found = _uv(args)
    elif tool == "poetry":
        found = _poetry(args)
    elif tool == "pipx":
        found = _pipx(args)
    if found is None:
        return None
    scan, specs = found
    names, bad = _classify(ecosystem, tool, specs)
    unverifiable = scan.unverifiable + bad + (["(names from xargs)"] if fed else [])
    if not names and not unverifiable:
        return None  # a bare install: no new name
    return InstallRequest(ecosystem, tool, tuple(dict.fromkeys(names)), tuple(unverifiable), scan.doubt,
                          tuple(scan.options), program=argv[0])


# ---------- commands ----------

@dataclass(frozen=True)
class _Via:
    """What the runners around a command pass on to it: doubt, their options, their `VAR=x` prefixes, xargs input."""

    doubt: str = ""
    options: tuple[tuple[str, str], ...] = ()
    assignments: tuple[tuple[str, str], ...] = ()
    fed: bool = False
    capped: str = ""  # the ecosystem of a runner left unexpanded at a nesting cap (the command is the runner)


_DIRECT = _Via()
_RUNNER_ECOSYSTEM = {"npm": "npm", "npx": "npm", "pnpm": "npm", "corepack": "npm", "uv": "pypi", "poetry": "pypi",
                     "pipenv": "pypi"}
TOO_DEEP = "too deeply nested to check"
_Seen = set[tuple[str, _Via]]


def _commands(text: str, depth: int, seen: _Seen, via: _Via = _DIRECT,
              hops: int = 0) -> Iterator[tuple[shellparse.Command, _Via]]:
    """Every simple command, including groups, substitutions, strings run as shell code (`sh -c`, eval) and the
    command a runner runs (`uv run bash -c '..'`, `npx -c '..'`), each with what its runners pass on. A runner's
    command is re-parsed like any script, so shells, wrappers and further runners inside it are followed too."""
    for cmd in shellparse.walk(shellparse.parse(text)):
        yield cmd, via
        if depth < shellparse.MAX_DEPTH:
            for script in shellparse.scripts(cmd):
                yield from _script(script, depth + 1, seen, via, hops)
        argv = cmd.argv
        ran = _runner(argv) if argv and argv[0] != shellparse.SUB else None
        if ran is None:
            continue
        command, code, scan = ran
        if hops >= _RUNNER_DEPTH or (code is not None and depth >= shellparse.MAX_DEPTH):
            # left unexpanded: an install could hide in there, so it asks rather than passing unseen
            yield cmd, replace(via, capped=_RUNNER_ECOSYSTEM[shellparse.name(argv)])
            continue
        moved = "a wrapper runs it in another directory" if shellparse.wrapper_changes_directory(cmd.words) else ""
        inner = _Via(via.doubt or scan.doubt or moved, via.options + tuple(scan.options),
                     via.assignments + _prefix_assignments(cmd), via.fed or shellparse.wrapped_by(cmd.words, "xargs"))
        if code is not None:
            yield from _script(code, depth + 1, seen, inner, hops + 1)
        elif command:
            yield from _script(shlex.join(command), depth, seen, inner, hops + 1)


def _script(text: str, depth: int, seen: _Seen, via: _Via, hops: int) -> Iterator[tuple[shellparse.Command, _Via]]:
    """Each distinct (script, context) is expanded once, so repeating it cannot multiply the work."""
    if (text, via) not in seen:
        seen.add((text, via))
        yield from _commands(text, depth, seen, via, hops)


# Env var names (lower-cased prefixes) that registry and config detection reads; other assignments are dropped,
# so thousands of unrelated `export`s cannot slow the check down.
_CONFIG_ENV = ("npm_", "node_auth_token", "bun_", "yarn_", "pip_", "uv_", "xdg_config_home", "prefix", "path",
               "virtual_env", "conda_prefix")


def config_env(key: str) -> bool:
    """`key` is an environment variable that the registry config detection reads."""
    return key.lower().startswith(_CONFIG_ENV)


def _pairs(words: Iterable[str]) -> Iterator[tuple[str, str]]:
    for word in words:
        if shellparse.is_assignment(word):
            key, _, value = word.partition("=")
            if config_env(key):
                yield key, value


def _prefix_assignments(cmd: shellparse.Command) -> tuple[tuple[str, str], ...]:
    """`VAR=x npm i`: assignments that apply to this command only."""
    return tuple(_pairs(cmd.words[: len(cmd.words) - len(cmd.argv)]))


def _exports(cmd: shellparse.Command) -> tuple[tuple[str, str], ...]:
    """`export VAR=x`: assignments that apply to later commands (taken command-wide, which can only add doubt)."""
    if cmd.tool in ("export", "declare", "typeset"):
        return tuple(_pairs(cmd.argv[1:]))
    return ()


def _capped(requests: list[InstallRequest]) -> list[InstallRequest]:
    """At most MAX_NAMES distinct lookups per command; specs past the descriptions are counted."""
    seen: set[tuple[str, str]] = set()
    out = []
    for req in requests:
        names, extra = [], 0
        for name in dict.fromkeys(req.names):
            key = (req.ecosystem, name)
            if key in seen or len(seen) < MAX_NAMES:
                seen.add(key)
                names.append(name)
            else:
                extra += 1
        bad = [_display(s) for s in req.unverifiable[:MAX_DESCRIBED]]
        if len(req.unverifiable) > MAX_DESCRIBED:
            bad.append(f"{len(req.unverifiable) - MAX_DESCRIBED} more specs")
        if extra:
            bad.append(f"{extra} more packages (too many to check in budget)")
        out.append(InstallRequest(req.ecosystem, req.tool, tuple(names), tuple(bad), req.doubt, req.options,
                                  req.assignments, req.program))
    return out


def _parse(command: str) -> list[InstallRequest]:
    text = shellparse.strip_heredocs(command)  # heredoc bodies are data unless they feed a shell
    pairs = list(_commands(text, 0, set()))
    found: dict[InstallRequest, None] = {}  # identical installs (`npm i x; npm i x`) are checked once
    for cmd, via in pairs:
        argv = cmd.argv
        if not argv or argv[0] == shellparse.SUB:
            continue
        if via.capped:
            found[InstallRequest(via.capped, shellparse.name(argv), (), (TOO_DEEP,), program=argv[0])] = None
            continue
        request = _install(argv, via.fed or shellparse.wrapped_by(cmd.words, "xargs"))
        if request is None:
            continue
        doubt = request.doubt or via.doubt
        if not doubt and shellparse.wrapper_changes_directory(cmd.words):
            doubt = "a wrapper runs it in another directory"
        found[replace(request, doubt=doubt, options=request.options + via.options,
                      assignments=via.assignments + _prefix_assignments(cmd))] = None
    if not found:
        return []
    cmds = [cmd for cmd, _ in pairs]
    exports = tuple(pair for cmd in cmds for pair in _exports(cmd))
    tools = {cmd.tool for cmd in cmds}
    first = ("the command changes directory first" if tools & {"cd", "pushd"}
             else "the command loads a file into the environment first" if tools & {"source", "."} else "")
    out = []
    for req in found:
        out.append(replace(req, doubt=req.doubt or first, assignments=exports + req.assignments))
    return _capped(out)


def parse(command: str) -> list[InstallRequest]:
    """One request per install command that names packages (bare lockfile installs produce none)."""
    with shellparse.bounded() as budget:
        found = _parse(command)
    if budget.skipped:
        raise shellparse.TooComplex("part of the command was too large to check")
    return found
