"""Where would this install come from? Any sign of a registry other than the public one skips the package check.

The signals are read the way the tools read them, but as a union (a more specific setting never cancels a custom
one), because a private registry answers for names the public one has never seen. Config files are untrusted
input: read with a size cap, never opened when they are not regular files, and a file that cannot be read or
parsed counts as custom (no deny is ever built on config we could not read). Auth is presence only: values are
never read into a result, logged or returned.
"""
from __future__ import annotations

import configparser
import json
import os
import tomllib
from pathlib import Path
from typing import Any, Iterable, Mapping

from .. import fsutil
from . import allow
from .pkg_parse import UV_RUN_MARK, InstallRequest, normalize_pypi

MAX_CONFIG_BYTES = 256 * 1024
MAX_PROJECT_DEPTH = 64
SYSTEM_NPMRC = (Path("/opt/homebrew/etc/npmrc"), Path("/usr/local/etc/npmrc"))
SYSTEM_PIP = (Path("/etc/pip.conf"), Path("/etc/xdg/pip/pip.conf"), Path("/Library/Application Support/pip/pip.conf"))
SYSTEM_UV = (Path("/etc/uv/uv.toml"), Path("/etc/xdg/uv/uv.toml"))
NPM_PUBLIC = frozenset({"registry.npmjs.org", "registry.yarnpkg.com"})
PYPI_PUBLIC = frozenset({"pypi.org/simple", "pypi.python.org/simple", "files.pythonhosted.org"})
_NPM_ENV = ("npm_config_registry", "bun_config_registry", "yarn_registry", "yarn_npm_registry_server")
_NPM_TOKEN_ENV = ("npm_token", "node_auth_token", "yarn_npm_auth_token")
_PYPI_KEYS = frozenset({"index-url", "extra-index-url", "find-links", "index", "default-index"})
_PYPI_ENV = ("pip_index_url", "pip_extra_index_url", "pip_find_links", "uv_index", "uv_default_index",
             "uv_index_url", "uv_extra_index_url", "uv_find_links")
_PYPI_NO_INDEX_ENV = ("pip_no_index", "uv_no_index")
_PYPI_OPTIONS = frozenset({"index-url", "extra-index-url", "find-links", "index", "default-index"})


class _Unreadable:
    """A config file that exists but could not be read: counts as custom."""


UNREADABLE = _Unreadable()


def _read(path: Path) -> str | None | _Unreadable:
    """File text; None when absent; UNREADABLE when it is not a regular file, too big, or undecodable."""
    try:
        data = fsutil.read_capped(path, MAX_CONFIG_BYTES)
    except (OSError, ValueError):
        return UNREADABLE if os.path.lexists(path) else None
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return UNREADABLE


def _bare(url: str) -> str:
    text = url.strip().strip("\"'").lower()
    if "://" in text:
        text = text.split("://", 1)[1]
    return text.rstrip("/")


def npm_public(url: str) -> bool:
    return _bare(url) in NPM_PUBLIC


def pypi_public(url: str) -> bool:
    return _bare(url) in PYPI_PUBLIC


def _scope(name: str) -> str:
    return name.split("/", 1)[0] if name.startswith("@") else ""


def project_dirs(cwd: Path) -> list[Path]:
    """cwd and its parents up to the git root. Without a git root: up to the account home, or up to `/` when cwd
    is outside it, at most MAX_PROJECT_DEPTH directories (a project's .npmrc or pyproject.toml often sits above
    cwd even when the project is not a git checkout)."""
    start = Path(os.path.abspath(cwd))
    chain = [start, *start.parents][:MAX_PROJECT_DEPTH]
    for index, directory in enumerate(chain):
        if _exists(directory / ".git"):
            return chain[: index + 1]
    try:
        home = Path(os.path.abspath(allow.account_home()))
    except Exception:  # noqa: BLE001 - no passwd entry: walk the bounded chain
        return chain
    return chain[: chain.index(home) + 1] if home in chain else chain


def _exists(path: Path) -> bool:
    """Path.exists that treats an unanswerable question (a NUL byte, a permission error) as yes."""
    try:
        return path.exists()
    except Exception:  # noqa: BLE001 - an unanswerable question counts as yes
        return True


def _lower_env(env: Mapping[str, str]) -> dict[str, str]:
    return {k.lower(): v for k, v in env.items()}


class _Npm:
    """Facts from npm-family config files (shared by every request in one command)."""

    def __init__(self) -> None:
        self.default = False  # the default registry is not the public one
        self.scopes: set[str] = set()  # "@acme" scopes with their own registry
        self.all_scopes = False  # yarn npmScopes / bun install.scopes: every scoped name is custom
        self.auth = False

    def npmrc(self, text: str) -> None:
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line[0] in ";#[":
                continue
            key, eq, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if not eq:
                continue
            if key in ("_auth", "_authToken") or key.startswith("//registry.npmjs.org/") and \
                    key.endswith((":_authToken", ":_auth", ":_password")):
                self.auth = True
            elif key == "registry":
                self.default = self.default or not npm_public(value)
            elif key.startswith("@") and key.endswith(":registry") and not npm_public(value):
                self.scopes.add(key[: -len(":registry")].lower())

    def yarnrc(self, text: str) -> None:
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            key, _, value = line.partition(" ")
            key = key.strip("\"'")
            if key.startswith("@") and key.endswith(":registry"):
                if not npm_public(value):
                    self.scopes.add(key[: -len(":registry")].lower())
            elif "registry" in key.lower() and not npm_public(value):
                self.default = True

    def yarnrc_yml(self, text: str) -> None:
        for raw in text.splitlines():
            if raw[:1] in (" ", "\t", "#"):
                continue  # only top-level keys
            key, _, value = raw.partition(":")
            key = key.strip()
            if key == "npmRegistryServer" and not npm_public(value):
                self.default = True
            elif key == "npmScopes":
                self.all_scopes = True
            elif key in ("npmAuthToken", "npmAuthIdent", "npmRegistries"):
                self.auth = True

    def bunfig(self, data: dict[str, Any]) -> None:
        install = data.get("install")
        if not isinstance(install, dict):
            return
        registry = install.get("registry")
        if isinstance(registry, dict):
            if registry.get("token") or registry.get("username"):
                self.auth = True
            registry = registry.get("url", "")
        if registry is not None and not (isinstance(registry, str) and npm_public(registry)):
            self.default = True
        if install.get("scopes"):
            self.all_scopes = True


_NPM_FILE_ENV = ("xdg_config_home", "npm_config_userconfig", "npm_config_globalconfig", "npm_config_prefix",
                 "prefix", "path")
_PYPI_FILE_ENV = ("xdg_config_home", "pip_config_file", "virtual_env", "conda_prefix", "uv_config_file")


class Registries:
    """Registry facts for one command: each config file is read at most once and shared by every request."""

    def __init__(self, cwd: Path, env: Mapping[str, str]) -> None:
        self.cwd = Path(cwd)
        self.env = dict(env)
        self._texts: dict[Path, str | None | _Unreadable] = {}
        self._npm: dict[tuple, tuple[_Npm, bool]] = {}
        self._pypi: dict[tuple, tuple[bool, frozenset[str], bool]] = {}
        self._dirs: list[Path] | None = None
        self._base: dict[str, str] | None = None
        self._merged: dict[tuple[tuple[str, str], ...], dict[str, str]] = {}

    def _env(self, request: InstallRequest | None) -> dict[str, str]:
        """Hook environment plus the command's own assignments (`VAR=x npm i`, `export VAR=x; ...`), lower-cased.
        The base map is built once; each distinct set of assignments is merged once."""
        if self._base is None:
            self._base = _lower_env(self.env)
        if request is None or not request.assignments:
            return self._base
        if request.assignments not in self._merged:
            self._merged[request.assignments] = {**self._base, **_lower_env(dict(request.assignments))}
        return self._merged[request.assignments]

    # ----- files -----

    def _project(self) -> list[Path]:
        if self._dirs is None:
            self._dirs = project_dirs(self.cwd)
        return self._dirs

    def _text(self, path: Path | None) -> str | None | _Unreadable:
        """A config file's text. Any failure, or a path that could not even be built (None), is UNREADABLE."""
        if path is None:
            return UNREADABLE
        if path not in self._texts:
            try:
                self._texts[path] = _read(path)
            except Exception:  # noqa: BLE001 - never a deny built on config we could not read
                self._texts[path] = UNREADABLE
        return self._texts[path]

    def _toml(self, path: Path | None) -> dict[str, Any] | None | _Unreadable:
        text = self._text(path)
        if text is None or isinstance(text, _Unreadable):
            return text
        try:
            return tomllib.loads(text)
        except Exception:  # noqa: BLE001 - TOMLDecodeError, RecursionError (deep nesting), ValueError (huge ints)
            return UNREADABLE

    def _homes(self) -> list[Path]:
        """HOME and the account's home: a project env block can move HOME, so both are read (union)."""
        homes = [Path.home()]
        try:
            account = allow.account_home()
        except (KeyError, OSError):
            return homes
        return homes if account == homes[0] else homes + [account]

    def _config_dirs(self, env: Mapping[str, str]) -> list[Path]:
        found = [Path(env["xdg_config_home"])] if env.get("xdg_config_home") else []
        return found + [home / ".config" for home in self._homes()]

    def _user_path(self, value: str) -> Path | None:
        """A path from the environment, `~` expanded; None when it cannot be built (`~nosuchuser`)."""
        try:
            return self.cwd / Path(value).expanduser()
        except Exception:  # noqa: BLE001 - counts as an unreadable config file
            return None

    # ----- npm -----

    def _npm_files(self, env: Mapping[str, str]) -> Iterable[tuple[str, Path]]:
        for directory in self._project():
            yield "npmrc", directory / ".npmrc"
            yield "yarnrc", directory / ".yarnrc"
            yield "yml", directory / ".yarnrc.yml"
            yield "bunfig", directory / "bunfig.toml"
        for home in self._homes():
            yield "npmrc", home / ".npmrc"
            yield "yarnrc", home / ".yarnrc"
            yield "yml", home / ".yarnrc.yml"
            yield "bunfig", home / ".bunfig.toml"
        for config in self._config_dirs(env):
            yield "bunfig", config / ".bunfig.toml"
        # pnpm's global config (npmrc syntax): registry settings in `rc`, logins in `auth.ini`
        pnpm_dirs = [config / "pnpm" for config in self._config_dirs(env)]
        pnpm_dirs += [home / "Library" / "Preferences" / "pnpm" for home in self._homes()]
        for directory in pnpm_dirs:
            yield "npmrc", directory / "rc"
            yield "npmrc", directory / "auth.ini"
        for key in ("npm_config_userconfig", "npm_config_globalconfig"):
            if env.get(key):
                yield "npmrc", self._user_path(env[key])
        prefixes = [Path(env[k]) for k in ("npm_config_prefix", "prefix") if env.get(k)]
        for entry in env.get("path", "").split(os.pathsep):
            if entry and os.path.exists(os.path.join(entry, "npm")):
                prefixes.append(Path(entry).parent)  # <prefix>/bin/npm reads <prefix>/etc/npmrc
        for prefix in prefixes:
            yield "npmrc", prefix / "etc" / "npmrc"
        for path in SYSTEM_NPMRC:
            yield "npmrc", path

    def _npm_facts(self, env: Mapping[str, str]) -> tuple[_Npm, bool]:
        """(facts, any file unreadable)."""
        key = tuple(env.get(k) for k in _NPM_FILE_ENV)
        if key not in self._npm:
            facts, bad = _Npm(), False
            for kind, path in self._npm_files(env):
                text = self._text(path)
                if text is None:
                    continue
                if isinstance(text, _Unreadable):
                    bad = True
                elif kind == "npmrc":
                    facts.npmrc(text)
                elif kind == "yarnrc":
                    facts.yarnrc(text)
                elif kind == "yml":
                    facts.yarnrc_yml(text)
                else:
                    data = self._toml(path)
                    if isinstance(data, dict):
                        facts.bunfig(data)
                    else:
                        bad = True
            self._npm[key] = (facts, bad)
        return self._npm[key]

    def _npm_custom(self, request: InstallRequest, name: str) -> bool:
        scope = _scope(name).lower()
        for option, value in request.options:
            if option == "registry" and not npm_public(value):
                return True
            if option in ("userconfig", "globalconfig", "config", "use-yarnrc"):
                return True  # another config file, which this check does not follow
            if scope and option.lower() == f"{scope}:registry" and not npm_public(value):
                return True
        env = self._env(request)
        if any(key in env and not npm_public(env[key]) for key in _NPM_ENV):
            return True
        scoped_env = env.get(f"npm_config_{scope}:registry") if scope else None
        if scope and (env.get("yarn_npm_scopes") or scoped_env is not None and not npm_public(scoped_env)):
            return True
        facts, bad = self._npm_facts(env)
        return bad or facts.default or bool(scope) and (facts.all_scopes or scope in facts.scopes)

    def npm_auth(self, request: InstallRequest | None = None) -> bool:
        """An npmjs login is configured (presence only): a private scoped package then 404s for us but not for it."""
        env = self._env(request)
        return any(env.get(key) for key in _NPM_TOKEN_ENV) or self._npm_facts(env)[0].auth

    def _npm_workspace(self) -> bool:
        for directory in self._project():
            if _exists(directory / "pnpm-workspace.yaml") or _exists(directory / "lerna.json"):
                return True
            text = self._text(directory / "package.json")
            if text is None:
                continue
            if isinstance(text, _Unreadable):
                return True
            try:
                data = json.loads(text)
            except Exception:  # noqa: BLE001 - unreadable: assume a workspace
                return True
            if not isinstance(data, dict) or "workspaces" in data:
                return True
        return False

    # ----- PyPI -----

    @staticmethod
    def _pip_conf(text: str) -> bool:
        try:
            return Registries._pip_conf_custom(text)
        except Exception:  # noqa: BLE001 - never a deny built on config we could not read
            return True

    @staticmethod
    def _pip_conf_custom(text: str) -> bool:
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.read_string(text)
        for section in parser.sections():
            for key, value in parser.items(section):
                key = key.replace("_", "-")
                if key == "no-index" and value.strip().lower() not in ("false", "0", "no", "off", ""):
                    return True
                if key in _PYPI_KEYS and any(not pypi_public(v) for v in value.split()):
                    return True
        return False

    @staticmethod
    def _uv_table(table: Any) -> bool:
        if not isinstance(table, dict):
            return False
        for key, value in table.items():
            if key == "no-index" and value:
                return True
            if key in ("index-url", "default-index") and not (isinstance(value, str) and pypi_public(value)):
                return True
            if key in ("extra-index-url", "find-links"):
                values = value if isinstance(value, list) else [value]
                if any(not (isinstance(v, str) and pypi_public(v)) for v in values):
                    return True
            if key == "index":
                for entry in value if isinstance(value, list) else [value]:
                    url = entry.get("url") if isinstance(entry, dict) else entry
                    if not (isinstance(url, str) and pypi_public(url)):
                        return True
        return False

    def _pip_files(self, env: Mapping[str, str], venv: Path | None) -> list[Path]:
        files = []
        if env.get("pip_config_file") and env["pip_config_file"] != os.devnull:
            files.append(self._user_path(env["pip_config_file"]))
        for key in ("virtual_env", "conda_prefix"):  # pip's site config lives in the active environment
            if env.get(key):
                files.append(Path(env[key]) / "pip.conf")
        if venv is not None:
            files.append(venv / "pip.conf")
        for config in self._config_dirs(env):
            files.append(config / "pip" / "pip.conf")
        for home in self._homes():
            files.append(home / ".pip" / "pip.conf")
            files.append(home / "Library" / "Application Support" / "pip" / "pip.conf")
        return files + list(SYSTEM_PIP)

    def _uv_files(self, env: Mapping[str, str]) -> list[Path]:
        files = [d / "uv.toml" for d in self._project()]
        files += [c / "uv" / "uv.toml" for c in self._config_dirs(env)]
        if env.get("uv_config_file"):
            files.append(self._user_path(env["uv_config_file"]))
        return files + list(SYSTEM_UV)

    def _pypi_facts(self, env: Mapping[str, str], venv: Path | None) -> tuple[bool, frozenset[str], bool]:
        """(custom index configured, names with a [tool.uv.sources] entry, inside a uv workspace)."""
        key = (tuple(env.get(k) for k in _PYPI_FILE_ENV), venv)
        if key in self._pypi:
            return self._pypi[key]
        custom, sources, workspace = False, set(), False
        for path in self._pip_files(env, venv):
            text = self._text(path)
            if isinstance(text, _Unreadable) or (text is not None and self._pip_conf(text)):
                custom = True
        for path in self._uv_files(env):
            data = self._toml(path)
            if isinstance(data, _Unreadable) or isinstance(data, dict) and \
                    (self._uv_table(data) or self._uv_table(data.get("pip"))):
                custom = True
        for directory in self._project():
            data = self._toml(directory / "pyproject.toml")
            if isinstance(data, _Unreadable):
                custom = True
                continue
            tool = data.get("tool") if isinstance(data, dict) else None
            if not isinstance(tool, dict):
                continue
            uv = tool.get("uv")
            if isinstance(uv, dict):
                custom = custom or self._uv_table(uv) or self._uv_table(uv.get("pip"))
                if isinstance(uv.get("sources"), dict):
                    sources.update(normalize_pypi(str(k)) for k in uv["sources"])
                workspace = workspace or "workspace" in uv
            poetry = tool.get("poetry")
            if isinstance(poetry, dict) and poetry.get("source"):
                custom = True
        self._pypi[key] = (custom, frozenset(sources), workspace)
        return self._pypi[key]

    def _venv(self, request: InstallRequest) -> Path | None:
        """`.venv/bin/pip` (or its python) reads `.venv/pip.conf`."""
        return (self.cwd / request.program).parent.parent if "/" in request.program else None

    def _pypi_custom(self, request: InstallRequest, name: str) -> bool:
        for option, value in request.options:
            if option in ("no-index", "source", "config-file"):
                return True
            if option in _PYPI_OPTIONS and not pypi_public(value):
                return True
        env = self._env(request)
        for key in _PYPI_ENV:
            if key in env:
                values = env[key].split() or [""]
                if key == "uv_index":
                    values = [v.rpartition("=")[2] for v in values]  # UV_INDEX="name=url ..."
                if any(not pypi_public(v) for v in values):
                    return True
        if any(env.get(key) for key in _PYPI_NO_INDEX_ENV):
            return True
        custom, sources, _ = self._pypi_facts(env, self._venv(request))
        return custom or normalize_pypi(name) in sources

    # ----- public -----

    def custom(self, request: InstallRequest, name: str) -> bool:
        if UV_RUN_MARK in request.options and self._env(request).get("uv_env_file"):
            return True  # `uv run` loads $UV_ENV_FILE, which can set any registry variable
        if request.ecosystem == "npm":
            return self._npm_custom(request, name)
        return self._pypi_custom(request, name)

    def workspace(self, request: InstallRequest) -> bool:
        """A local workspace can satisfy a name the public registry does not have (npm/pnpm/yarn/bun, uv)."""
        if request.ecosystem == "npm":
            return self._npm_workspace()
        return self._pypi_facts(self._env(request), None)[2]


def custom_registry(request: InstallRequest, name: str, cwd: Path, env: Mapping[str, str]) -> bool:
    return Registries(cwd, env).custom(request, name)


def npm_auth_configured(cwd: Path, env: Mapping[str, str]) -> bool:
    return Registries(cwd, env).npm_auth()


def local_workspace(request: InstallRequest, cwd: Path, env: Mapping[str, str] | None = None) -> bool:
    return Registries(cwd, env or {}).workspace(request)
