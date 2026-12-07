"""registry_config: any sign of a non-public registry skips the check; unreadable config counts as custom."""
import os
from pathlib import Path

import pytest

from sekure.security import pkg_parse, registry_config

PRIVATE = "https://npm.corp.example/"


@pytest.fixture(autouse=True)
def no_system_config(monkeypatch, tmp_path):
    """System-wide config files of the machine running the tests must not leak in."""
    system = tmp_path / "system"
    monkeypatch.setattr(registry_config, "SYSTEM_NPMRC", (system / "npmrc",))
    monkeypatch.setattr(registry_config, "SYSTEM_PIP", (system / "pip.conf",))
    monkeypatch.setattr(registry_config, "SYSTEM_UV", (system / "uv.toml",))
    return system


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "app").mkdir()
    return root


def request(command):
    (req,) = pkg_parse.parse(command)
    return req


def custom(command, cwd, env=None, name=None):
    req = request(command)
    return registry_config.custom_registry(req, name or req.names[0], cwd, env or {})


# ---------- npm family ----------

@pytest.mark.parametrize("command,expected", [
    (f"npm i --registry {PRIVATE} foo", True),
    ("npm i --registry https://registry.npmjs.org/ foo", False),
    ("npm i --registry=http://registry.npmjs.org foo", False),
    ("npm i --registry registry.yarnpkg.com foo", False),
    ("npm i --registry '' foo", True),
    (f"npm i --reg {PRIVATE} foo", True),
    (f"bun add --registry={PRIVATE} foo", True),
    (f"pnpm add --registry {PRIVATE} foo", True),
    (f"yarn --registry {PRIVATE} add foo", True),
    ("npm i --userconfig ./other.npmrc foo", True),
    ("bun add -c other.toml foo", True),
    ("yarn add --use-yarnrc .other foo", True),
    (f"npm_config_registry={PRIVATE} npm i foo", True),
    (f"export NPM_CONFIG_REGISTRY={PRIVATE}; npm i foo", True),
    ("npm i foo", False),
])
def test_npm_command_line(project, command, expected):
    assert custom(command, project) is expected


def test_npm_scoped_flag_only_covers_its_scope(project):
    command = f"npm i --@acme:registry={PRIVATE} @acme/a @other/b c"
    assert custom(command, project, name="@acme/a")
    assert not custom(command, project, name="@other/b")
    assert not custom(command, project, name="c")


@pytest.mark.parametrize("env,name,expected", [
    ({"npm_config_registry": PRIVATE}, "foo", True),
    ({"NPM_CONFIG_REGISTRY": PRIVATE}, "foo", True),
    ({"Npm_Config_Registry": PRIVATE}, "foo", True),
    ({"npm_config_registry": "https://registry.npmjs.org/"}, "foo", False),
    ({"npm_config_@acme:registry": PRIVATE}, "@acme/x", True),
    ({"NPM_CONFIG_@ACME:REGISTRY": PRIVATE}, "@acme/x", True),
    ({"npm_config_@acme:registry": PRIVATE}, "foo", False),
    ({"BUN_CONFIG_REGISTRY": PRIVATE}, "foo", True),
    ({"YARN_REGISTRY": PRIVATE}, "foo", True),
    ({"YARN_NPM_REGISTRY_SERVER": PRIVATE}, "foo", True),
    ({"YARN_NPM_SCOPES": "acme"}, "@acme/x", True),
    ({"YARN_NPM_SCOPES": "acme"}, "foo", False),
    ({"PIP_INDEX_URL": PRIVATE}, "foo", False),
])
def test_npm_environment(project, env, name, expected):
    assert custom(f"npm i {name}", project, env) is expected


@pytest.mark.parametrize("filename,text,name,expected", [
    (".npmrc", f"registry={PRIVATE}\n", "foo", True),
    (".npmrc", f"registry = \"{PRIVATE}\"\n", "foo", True),
    (".npmrc", "registry=https://registry.npmjs.org/\n", "foo", False),
    (".npmrc", "; registry=https://x\n# registry=https://y\n", "foo", False),
    (".npmrc", "registry=${MY_REGISTRY}\n", "foo", True),
    (".npmrc", f"@acme:registry={PRIVATE}\n", "@acme/x", True),
    (".npmrc", f"@acme:registry={PRIVATE}\n", "@other/x", False),
    (".npmrc", f"@acme:registry={PRIVATE}\n", "foo", False),
    (".yarnrc", f'registry "{PRIVATE}"\n', "foo", True),
    (".yarnrc", 'registry "https://registry.yarnpkg.com"\n', "foo", False),
    (".yarnrc", f'"@acme:registry" "{PRIVATE}"\n', "@acme/x", True),
    (".yarnrc", f'"@acme:registry" "{PRIVATE}"\n', "foo", False),
    (".yarnrc.yml", f'npmRegistryServer: "{PRIVATE}"\n', "foo", True),
    (".yarnrc.yml", "npmRegistryServer: 'https://registry.yarnpkg.com'\n", "foo", False),
    (".yarnrc.yml", "npmScopes:\n  acme:\n    npmRegistryServer: x\n", "@other/x", True),
    (".yarnrc.yml", "npmScopes:\n  acme:\n    npmRegistryServer: x\n", "foo", False),
    ("bunfig.toml", f'[install]\nregistry = "{PRIVATE}"\n', "foo", True),
    ("bunfig.toml", f'[install.registry]\nurl = "{PRIVATE}"\n', "foo", True),
    ("bunfig.toml", '[install]\nregistry = "https://registry.npmjs.org"\n', "foo", False),
    ("bunfig.toml", '[install.scopes]\nacme = "https://x/"\n', "@any/x", True),
    ("bunfig.toml", '[install.scopes]\nacme = "https://x/"\n', "foo", False),
    ("bunfig.toml", "[install\nbroken", "foo", True),
])
def test_npm_project_files(project, filename, text, name, expected):
    (project / filename).write_text(text)
    assert custom(f"npm i {name}", project / "app") is expected


def test_npm_files_above_the_git_root_are_ignored(tmp_path, project):
    (tmp_path / ".npmrc").write_text(f"registry={PRIVATE}\n")
    assert not custom("npm i foo", project / "app")


def test_npm_without_git_root_reads_parents(tmp_path):
    outer = tmp_path / "outer"
    (outer / "inner").mkdir(parents=True)
    (outer / ".npmrc").write_text(f"registry={PRIVATE}\n")
    assert custom("npm i foo", outer / "inner")


def test_without_git_root_the_walk_stops_at_the_account_home(tmp_path):
    (Path.home() / "proj" / "src").mkdir(parents=True)
    above = Path.home().parent / ".npmrc"
    assert not above.exists()
    assert registry_config.project_dirs(Path.home() / "proj" / "src")[-1] == Path.home()


def test_without_git_root_the_walk_is_bounded(tmp_path):
    deep = tmp_path.joinpath(*["d"] * 80)
    deep.mkdir(parents=True)
    assert len(registry_config.project_dirs(deep)) == registry_config.MAX_PROJECT_DEPTH


def test_no_git_root_project_config_in_a_parent(tmp_path):
    root = tmp_path / "app"
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text('{"name": "app"}')
    (root / ".npmrc").write_text(f"registry={PRIVATE}\n")
    (root / "pyproject.toml").write_text('[[tool.uv.index]]\nname = "corp"\nurl = "https://pypi.corp/simple"\n')
    assert custom("npm i foo", root / "src")
    assert custom("uv add foo", root / "src")


def test_no_git_root_workspace_member(tmp_path):
    root = tmp_path / "mono"
    member = root / "packages" / "a"
    member.mkdir(parents=True)
    (root / "package.json").write_text('{"workspaces": ["packages/*"]}')
    (member / "package.json").write_text('{"name": "a"}')
    assert registry_config.local_workspace(request("npm i internal-b"), member)
    uv_root = tmp_path / "uvmono"
    (uv_root / "pkgs" / "a").mkdir(parents=True)
    (uv_root / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["pkgs/*"]\n')
    (uv_root / "pkgs" / "a" / "pyproject.toml").write_text('[project]\nname = "a"\n')
    assert registry_config.local_workspace(request("uv add internal-b"), uv_root / "pkgs" / "a")
    (uv_root / "pyproject.toml").write_text('[tool.uv.sources]\ninternal-b = { workspace = true }\n')
    assert custom("uv add internal-b", uv_root / "pkgs" / "a")


@pytest.mark.parametrize("relative,text", [
    (".npmrc", f"registry={PRIVATE}\n"),
    (".yarnrc", f"registry {PRIVATE}\n"),
    (".yarnrc.yml", f"npmRegistryServer: {PRIVATE}\n"),
    (".bunfig.toml", f'[install]\nregistry = "{PRIVATE}"\n'),
])
def test_npm_user_files(project, relative, text):
    (Path.home() / relative).write_text(text)
    assert custom("npm i foo", project)


def test_npm_xdg_bunfig(project, tmp_path):
    xdg = tmp_path / "xdg"
    xdg.mkdir()
    (xdg / ".bunfig.toml").write_text(f'[install]\nregistry = "{PRIVATE}"\n')
    assert custom("bun add foo", project, {"XDG_CONFIG_HOME": str(xdg)})


def test_npm_user_config_from_env_is_read(project, tmp_path):
    other = tmp_path / "other.npmrc"
    other.write_text(f"registry={PRIVATE}\n")
    assert custom("npm i foo", project, {"npm_config_userconfig": str(other)})
    assert not custom("npm i foo", project, {"npm_config_userconfig": str(tmp_path / "missing")})


def test_npm_system_files(project, no_system_config):
    no_system_config.mkdir()
    (no_system_config / "npmrc").write_text(f"registry={PRIVATE}\n")
    assert custom("npm i foo", project)


def test_npm_global_config_beside_npm_on_path(project, tmp_path):
    prefix = tmp_path / "node"
    (prefix / "bin").mkdir(parents=True)
    (prefix / "bin" / "npm").write_text("")
    (prefix / "etc").mkdir()
    env = {"PATH": f"/nonexistent:{prefix / 'bin'}"}
    assert not custom("npm i foo", project, env)
    (prefix / "etc" / "npmrc").write_text(f"registry={PRIVATE}\n")
    assert custom("npm i foo", project, env)
    assert custom("npm i foo", project, {"npm_config_prefix": str(prefix)})


@pytest.mark.parametrize("make", ["dir", "big", "binary"])
def test_unreadable_config_counts_as_custom(project, make):
    target = project / ".npmrc"
    if make == "dir":
        target.mkdir()
    elif make == "big":
        target.write_text("x=y\n" * 70_000)
    else:
        target.write_bytes(b"\xff\xfe\x00registry")
    assert custom("npm i foo", project)


def test_fifo_config_is_not_opened_for_reading(project):
    os.mkfifo(project / ".npmrc")
    assert custom("npm i foo", project)  # would block forever if opened without O_NONBLOCK


def test_symlinked_config_is_followed_but_bounded(project, tmp_path):
    real = tmp_path / "real.npmrc"
    real.write_text(f"registry={PRIVATE}\n")
    (project / ".npmrc").symlink_to(real)
    assert custom("npm i foo", project)


# ---------- npm auth ----------

@pytest.mark.parametrize("where,text,expected", [
    ("project", "//registry.npmjs.org/:_authToken=${NPM_TOKEN}\n", True),
    ("home", "//registry.npmjs.org/:_authToken=abc\n", True),
    ("home", "//registry.npmjs.org/:_auth=abc\n", True),
    ("home", "_authToken=abc\n", True),
    ("home", "//npm.corp.example/:_authToken=abc\n", False),
    ("home", "registry=https://registry.npmjs.org/\n", False),
])
def test_npm_auth_from_npmrc(project, where, text, expected):
    folder = project if where == "project" else Path.home()
    (folder / ".npmrc").write_text(text)
    assert registry_config.npm_auth_configured(project, {}) is expected


@pytest.mark.parametrize("env", [{"NPM_TOKEN": "x"}, {"NODE_AUTH_TOKEN": "x"}, {"YARN_NPM_AUTH_TOKEN": "x"}])
def test_npm_auth_from_env(project, env):
    assert registry_config.npm_auth_configured(project, env)
    assert not registry_config.npm_auth_configured(project, {})


def test_npm_auth_from_yarnrc_yml(project):
    (Path.home() / ".yarnrc.yml").write_text("npmAuthToken: abc\n")
    assert registry_config.npm_auth_configured(project, {})


# ---------- local workspaces ----------

@pytest.mark.parametrize("filename,text,expected", [
    ("package.json", '{"name": "r", "workspaces": ["packages/*"]}', True),
    ("package.json", '{"name": "r", "dependencies": {}}', False),
    ("package.json", '{"name": ', True),
    ("pnpm-workspace.yaml", "packages:\n  - 'packages/*'\n", True),
    ("lerna.json", "{}", True),
])
def test_npm_workspace(project, filename, text, expected):
    (project / filename).write_text(text)
    assert registry_config.local_workspace(request("npm i foo"), project / "app") is expected


def test_uv_workspace(project):
    (project / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["packages/*"]\n')
    assert registry_config.local_workspace(request("uv add foo"), project / "app")
    assert not registry_config.local_workspace(request("npm i foo"), project / "app")


# ---------- PyPI family ----------

PYPI_PRIVATE = "https://pypi.corp.example/simple"


@pytest.mark.parametrize("command,expected", [
    (f"pip install -i {PYPI_PRIVATE} foo", True),
    ("pip install -i https://pypi.org/simple foo", False),
    ("pip install --index-url https://pypi.org/simple/ foo", False),
    ("pip install --index-url https://pypi.python.org/simple foo", False),
    (f"pip install --extra-index-url {PYPI_PRIVATE} foo", True),
    ("pip install -f ./wheels foo", True),
    ("pip install --find-links https://files.pythonhosted.org foo", False),
    ("pip install --no-index foo", True),
    (f"uv add --index {PYPI_PRIVATE} foo", True),
    (f"uv add --default-index {PYPI_PRIVATE} foo", True),
    (f"uv pip install --index-url {PYPI_PRIVATE} foo", True),
    ("uv add --config-file x.toml foo", True),
    ("poetry add --source corp foo", True),
    (f"PIP_INDEX_URL={PYPI_PRIVATE} pip install foo", True),
    ("pip install foo", False),
])
def test_pypi_command_line(project, command, expected):
    assert custom(command, project) is expected


@pytest.mark.parametrize("env,expected", [
    ({"PIP_INDEX_URL": PYPI_PRIVATE}, True),
    ({"PIP_EXTRA_INDEX_URL": f"https://pypi.org/simple {PYPI_PRIVATE}"}, True),
    ({"PIP_EXTRA_INDEX_URL": "https://pypi.org/simple"}, False),
    ({"PIP_FIND_LINKS": "/wheels"}, True),
    ({"PIP_NO_INDEX": "1"}, True),
    ({"UV_INDEX": f"corp={PYPI_PRIVATE}"}, True),
    ({"UV_DEFAULT_INDEX": PYPI_PRIVATE}, True),
    ({"UV_INDEX_URL": PYPI_PRIVATE}, True),
    ({"UV_EXTRA_INDEX_URL": PYPI_PRIVATE}, True),
    ({"UV_FIND_LINKS": "/wheels"}, True),
    ({"UV_NO_INDEX": "true"}, True),
    ({"NPM_CONFIG_REGISTRY": PRIVATE}, False),
])
def test_pypi_environment(project, env, expected):
    assert custom("pip install foo", project, env) is expected


def test_pip_config_file_from_env(project, tmp_path):
    conf = tmp_path / "pip.ini"
    conf.write_text(f"[global]\nindex-url = {PYPI_PRIVATE}\n")
    assert custom("pip install foo", project, {"PIP_CONFIG_FILE": str(conf)})
    assert not custom("pip install foo", project, {"PIP_CONFIG_FILE": os.devnull})


@pytest.mark.parametrize("text,expected", [
    (f"[global]\nindex-url = {PYPI_PRIVATE}\n", True),
    (f"[install]\nindex_url = {PYPI_PRIVATE}\n", True),
    (f"[global]\nextra-index-url =\n    https://pypi.org/simple\n    {PYPI_PRIVATE}\n", True),
    ("[global]\nfind-links = /wheels\n", True),
    ("[global]\nno-index = true\n", True),
    ("[global]\nindex-url = https://pypi.org/simple\ntimeout = 60\n", False),
    ("index-url = no section header\n", True),
])
def test_pip_conf_contents(project, tmp_path, text, expected):
    venv = tmp_path / "venv"
    venv.mkdir()
    (venv / "pip.conf").write_text(text)
    assert custom("pip install foo", project, {"VIRTUAL_ENV": str(venv)}) is expected


def test_pip_conf_of_the_active_conda_env(project, tmp_path):
    (tmp_path / "conda").mkdir()
    (tmp_path / "conda" / "pip.conf").write_text(f"[global]\nindex-url = {PYPI_PRIVATE}\n")
    assert custom("pip install foo", project, {"CONDA_PREFIX": str(tmp_path / "conda")})


def test_pip_conf_of_the_venv_that_runs_pip(project):
    venv = project / ".venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pip.conf").write_text(f"[global]\nindex-url = {PYPI_PRIVATE}\n")
    assert custom(".venv/bin/pip install foo", project)
    assert custom(".venv/bin/python -m pip install foo", project)
    assert not custom("pip install foo", project)


@pytest.mark.parametrize("relative", [".config/pip/pip.conf", ".pip/pip.conf",
                                      "Library/Application Support/pip/pip.conf"])
def test_pip_user_config(project, relative):
    target = Path.home() / relative
    target.parent.mkdir(parents=True)
    target.write_text(f"[global]\nindex-url = {PYPI_PRIVATE}\n")
    assert custom("pip install foo", project)


def test_pip_system_config(project, no_system_config):
    no_system_config.mkdir()
    (no_system_config / "pip.conf").write_text(f"[global]\nindex-url = {PYPI_PRIVATE}\n")
    assert custom("pip install foo", project)


@pytest.mark.parametrize("text,expected", [
    (f'[tool.uv]\nindex-url = "{PYPI_PRIVATE}"\n', True),
    (f'[tool.uv]\nextra-index-url = ["{PYPI_PRIVATE}"]\n', True),
    ('[tool.uv]\nfind-links = ["./wheels"]\n', True),
    ("[tool.uv]\nno-index = true\n", True),
    (f'[[tool.uv.index]]\nname = "corp"\nurl = "{PYPI_PRIVATE}"\n', True),
    ('[[tool.uv.index]]\nname = "pypi"\nurl = "https://pypi.org/simple"\n', False),
    (f'[tool.uv.pip]\nindex-url = "{PYPI_PRIVATE}"\n', True),
    ('[[tool.poetry.source]]\nname = "corp"\nurl = "https://x"\n', True),
    ('[project]\nname = "x"\n', False),
    ('[tool.uv\nbroken = ', True),
])
def test_pyproject(project, text, expected):
    (project / "pyproject.toml").write_text(text)
    assert custom("uv add foo", project / "app") is expected


def test_uv_sources_skip_only_their_names(project):
    (project / "pyproject.toml").write_text('[tool.uv.sources]\nMy_Lib = { path = "../lib" }\n')
    assert custom("uv add my-lib other", project, name="my-lib")
    assert not custom("uv add my-lib other", project, name="other")


@pytest.mark.parametrize("where", ["project", "user", "xdg", "system", "env"])
def test_uv_toml(project, tmp_path, no_system_config, where):
    text = f'index-url = "{PYPI_PRIVATE}"\n'
    env = {}
    if where == "project":
        (project / "uv.toml").write_text(text)
    elif where == "user":
        (Path.home() / ".config" / "uv").mkdir(parents=True)
        (Path.home() / ".config" / "uv" / "uv.toml").write_text(text)
    elif where == "xdg":
        (tmp_path / "xdg" / "uv").mkdir(parents=True)
        (tmp_path / "xdg" / "uv" / "uv.toml").write_text(text)
        env = {"XDG_CONFIG_HOME": str(tmp_path / "xdg")}
    elif where == "system":
        no_system_config.mkdir()
        (no_system_config / "uv.toml").write_text(text)
    else:
        (tmp_path / "custom.toml").write_text(text)
        env = {"UV_CONFIG_FILE": str(tmp_path / "custom.toml")}
    assert custom("uv add foo", project, env)


def test_uv_toml_pip_section(project):
    (project / "uv.toml").write_text(f'[pip]\nextra-index-url = ["{PYPI_PRIVATE}"]\n')
    assert custom("uv pip install foo", project)


def test_registries_object_reads_each_file_once(project, monkeypatch):
    (project / ".npmrc").write_text("x=y\n")
    reads = []
    real = registry_config._read

    def counting(path):
        reads.append(path)
        return real(path)

    monkeypatch.setattr(registry_config, "_read", counting)
    view = registry_config.Registries(project, {})
    for name in ("a", "b", "c"):
        view.custom(request(f"npm i {name}"), name)
    view.npm_auth()
    assert len(reads) == len(set(reads))


@pytest.mark.parametrize("filename,text", [
    ("package.json", "[" * 200_000),
    ("bunfig.toml", "a = " + "[" * 200_000),
    ("pyproject.toml", "a = " + "[" * 200_000),
    (".npmrc", "registry" * 30_000),
    (".yarnrc", '"' * 250_000),
    (".yarnrc.yml", "npmScopes" * 25_000),
])
def test_adversarial_config_is_bounded_and_never_raises(project, filename, text):
    import time
    (project / filename).write_text(text)
    view = registry_config.Registries(project, {})
    start = time.perf_counter()
    for command in ("npm i foo", "uv add foo"):
        req = request(command)
        view.custom(req, "foo")
        view.workspace(req)
    view.npm_auth()
    assert time.perf_counter() - start < 1.0  # generous: coverage tracing is on


BIGINT = "x = " + "9" * 5000 + "\n"  # tomllib raises ValueError (int digit limit), not TOMLDecodeError


@pytest.mark.parametrize("where,command", [("project", "pip install foo"), ("project", "uv add foo"),
                                           ("bunfig", "npm i foo"), ("project-bunfig", "bun add foo")])
def test_any_config_parse_error_counts_as_custom(project, where, command):
    if where == "project":
        (project / "pyproject.toml").write_text(BIGINT)
    elif where == "bunfig":
        (Path.home() / ".bunfig.toml").write_text(BIGINT)
    else:
        (project / "bunfig.toml").write_text(BIGINT)
    assert custom(command, project)


@pytest.mark.parametrize("key,command", [("npm_config_userconfig", "npm i foo"),
                                         ("npm_config_globalconfig", "npm i foo"),
                                         ("PIP_CONFIG_FILE", "pip install foo"),
                                         ("UV_CONFIG_FILE", "uv add foo")])
def test_unexpandable_config_path_counts_as_custom(project, key, command):
    assert custom(command, project, {key: "~nosuchuser-sekure/x"})


@pytest.mark.parametrize("key", ["npm_config_userconfig", "PIP_CONFIG_FILE", "UV_CONFIG_FILE", "VIRTUAL_ENV"])
def test_config_path_with_a_nul_byte_counts_as_custom_or_is_ignored(project, key):
    custom("pip install foo" if key != "npm_config_userconfig" else "npm i foo", project, {key: "a\x00b"})


def test_engine_never_check_errors_on_config(project, monkeypatch):
    from sekure.security import engine, pkg_registry
    from .pkg_fakes import FakeRegistry
    monkeypatch.setattr(pkg_registry, "_open", FakeRegistry(default=(404, {}, [b""])))
    (project / "pyproject.toml").write_text(BIGINT)
    decision = engine.evaluate_pre("Bash", {"command": "pip install ghost"}, project)
    assert decision.kind == "allow"  # custom: skipped, never a check-error deny


PNPM_DIRS = [("Library/Preferences/pnpm", {}), (".config/pnpm", {}), ("xdg/pnpm", {"XDG_CONFIG_HOME": "XDG"})]


@pytest.mark.parametrize("sub,env", PNPM_DIRS)
@pytest.mark.parametrize("command", ["pnpm add foo", "npm i foo"])
def test_pnpm_global_rc_sets_the_registry(project, sub, env, command):
    env = {k: str(Path.home() / "xdg") for k in env}
    directory = Path.home() / sub
    directory.mkdir(parents=True)
    assert not custom(command, project, env)
    (directory / "rc").write_text(f"registry={PRIVATE}\n")
    assert custom(command, project, env)


@pytest.mark.parametrize("sub,env", PNPM_DIRS)
def test_pnpm_auth_ini_counts_as_an_npm_login(project, sub, env):
    env = {k: str(Path.home() / "xdg") for k in env}
    directory = Path.home() / sub
    directory.mkdir(parents=True)
    assert not registry_config.npm_auth_configured(project, env)
    (directory / "auth.ini").write_text("//registry.npmjs.org/:_authToken=abc\n")
    assert registry_config.npm_auth_configured(project, env)


def test_pnpm_scoped_registry_in_rc(project):
    directory = Path.home() / ".config" / "pnpm"
    directory.mkdir(parents=True)
    (directory / "rc").write_text(f"@corp:registry={PRIVATE}\n")
    assert custom("pnpm add @corp/x", project)
    assert not custom("pnpm add other", project)
