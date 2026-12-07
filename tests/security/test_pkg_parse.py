"""pkg_parse: which install commands name which packages, and when the parse is confident enough to deny."""
import shlex

import pytest

from sekure.security import pkg_parse, shellparse

from .corpus_pkg import (CASES, FLAGS_THAT_ADD_DOUBT, NO_REQUEST, RUNNER_PREFIXES, RUNNERS_THAT_ADD_DOUBT,
                         VALUED_OPTION_PREFIXES)


def summary(requests):
    return [(r.ecosystem, r.tool, r.names, len(r.unverifiable), r.confident) for r in requests]


@pytest.mark.parametrize("command", NO_REQUEST)
def test_no_request(command):
    assert pkg_parse.parse(command) == []


@pytest.mark.parametrize("command,expected", CASES)
def test_corpus(command, expected):
    assert summary(pkg_parse.parse(command)) == expected


def valued_options():
    for key, prefix in VALUED_OPTION_PREFIXES.items():
        table = pkg_parse.OPTIONS[key]
        for opt in sorted(table.valued):
            yield key, prefix, f"--{opt}"
        for short in sorted(table.short_valued):
            yield key, prefix, f"-{short}"


@pytest.mark.parametrize("key,prefix,option", list(valued_options()))
def test_value_of_a_valued_option_is_never_a_package(key, prefix, option):
    requests = pkg_parse.parse(f"{prefix} {option} ghostval realpkg")
    assert requests, f"{key} {option}"
    names = [n for r in requests for n in r.names]
    table = pkg_parse.OPTIONS[key]
    if option.lstrip("-") in table.specs or table.aliases.get(option.lstrip("-")) in table.specs:
        assert names == ["realpkg", "ghostval"], (key, option, names)  # the value is a package too
    else:
        assert "ghostval" not in names and names in (["realpkg"], []), (key, option, names)


@pytest.mark.parametrize("key", sorted(pkg_parse.OPTIONS))
def test_option_tables_do_not_overlap(key):
    table = pkg_parse.OPTIONS[key]
    assert not table.valued & table.flags, key
    assert not set(table.short_valued) & set(table.short_flags), key


@pytest.mark.parametrize("key,prefix", sorted(VALUED_OPTION_PREFIXES.items()))
def test_every_flag_keeps_the_parse_confident(key, prefix):
    table = pkg_parse.OPTIONS[key]
    for flag in sorted(table.flags):
        if (key, flag) in FLAGS_THAT_ADD_DOUBT:
            continue
        (request,) = pkg_parse.parse(f"{prefix} --{flag} realpkg")
        assert request.names == ("realpkg",) and request.confident, (key, flag)


def runner_options():
    for key, prefix in RUNNER_PREFIXES.items():
        table = pkg_parse.OPTIONS[key]
        for opt in sorted(table.valued):
            yield key, prefix, f"--{opt}", True
        for short in sorted(table.short_valued):
            yield key, prefix, f"-{short}", True
        for opt in sorted(table.flags):
            yield key, prefix, f"--{opt}", False


@pytest.mark.parametrize("key,prefix,option,valued", list(runner_options()))
def test_runner_options_end_before_the_command(key, prefix, option, valued):
    value = " ghostval" if valued else ""
    requests = pkg_parse.parse(f"{prefix} {option}{value} pip install realpkg")
    if option in ("--call", "-c") and key == "npm-exec" or option == "--shell-mode":
        return  # the value is a shell string, or the words are one; doubt is all we can say
    (request,) = requests
    assert request.names == ("realpkg",), (key, option)
    table = pkg_parse.OPTIONS[key]
    name = table.aliases.get(option.lstrip("-"), option.lstrip("-"))
    expect_doubt = (name in table.dirs or name in table.opaque or (key, name) in FLAGS_THAT_ADD_DOUBT
                    or key in RUNNERS_THAT_ADD_DOUBT)
    assert request.confident is not expect_doubt, (key, option, request.doubt)


def test_reason_for_doubt_names_the_option():
    (request,) = pkg_parse.parse("npm i --frobnicate foo")
    assert "--frobnicate" in request.doubt
    (request,) = pkg_parse.parse("cd web && npm i foo")
    assert "directory" in request.doubt


def test_options_and_assignments_are_kept_for_registry_checks():
    (request,) = pkg_parse.parse("npm_config_registry=https://x npm i --registry https://y --@acme:registry=https://z foo")
    assert ("npm_config_registry", "https://x") in request.assignments
    assert ("registry", "https://y") in request.options and ("@acme:registry", "https://z") in request.options
    assert request.names == ("foo",) and request.confident


def test_exported_variables_apply_to_later_installs():
    (request,) = pkg_parse.parse("export PIP_INDEX_URL=https://x; pip install foo")
    assert ("PIP_INDEX_URL", "https://x") in request.assignments


def test_short_aliases_are_recorded_under_long_names():
    (request,) = pkg_parse.parse("pip install -i https://x -f /wheels foo")
    assert ("index-url", "https://x") in request.options and ("find-links", "/wheels") in request.options


def test_unverifiable_specs_are_described():
    (request,) = pkg_parse.parse("pip install -r requirements.txt ./x $(cat y)")
    assert request.unverifiable == ("-r requirements.txt", "./x", "$(…)")


def test_more_than_sixteen_names_are_unverifiable():
    names = [f"pkg{i}" for i in range(20)]
    (request,) = pkg_parse.parse("npm i " + " ".join(names))
    assert request.names == tuple(names[:16])
    assert request.unverifiable == ("4 more packages (too many to check in budget)",)


def test_name_cap_counts_distinct_names_across_commands():
    first = " ".join(f"a{i}" for i in range(10))
    second = " ".join(f"b{i}" for i in range(10))
    requests = pkg_parse.parse(f"npm i {first} a0 && pip install {second}")
    assert sum(len(r.names) for r in requests) == 16  # a0 twice is one name
    assert requests[1].unverifiable == ("4 more packages (too many to check in budget)",)


def test_unverifiable_specs_are_capped():
    (request,) = pkg_parse.parse("npm i " + " ".join(f"./d{i}" for i in range(300)))
    assert len(request.unverifiable) <= 9 and request.unverifiable[-1].startswith("292 more")


def test_long_unverifiable_spec_is_truncated():
    (request,) = pkg_parse.parse("pip install https://example.com/" + "x" * 500)
    assert len(request.unverifiable[0]) <= 81


def test_pypi_normalization():
    assert pkg_parse.normalize_pypi("Foo__Bar.baz-Qux") == "foo-bar-baz-qux"


def test_token_overflow_raises_too_complex():
    with pytest.raises(shellparse.TooComplex):
        pkg_parse.parse("npm i foo; " + "a;" * 9000)


@pytest.mark.parametrize("command,expected", [
    ("env -C d npm i x", True), ("env --chdir=d npm i x", True), ("sudo -D d ls", True), ("sudo --chdir d ls", True),
    ("env -iC d ls", True), ("sudo -u root env -C d ls", True), ("env -u HOME ls", False), ("sudo -u root ls", False),
    ("nice -n 5 ls", False), ("ls -C", False), ("timeout 5 env -C d ls", True),
])
def test_shellparse_reports_wrappers_that_change_directory(command, expected):
    assert shellparse.wrapper_changes_directory(command.split()) is expected


def test_wrapper_directory_change_is_the_doubt():
    (request,) = pkg_parse.parse("env -C sub npm i foo")
    assert "another directory" in request.doubt


def test_prefix_assignments_belong_to_their_own_command():
    npm, pip = pkg_parse.parse("A_npm_config_registry=1 npm_config_registry=https://x npm i foo; "
                               "PIP_INDEX_URL=https://y pip install bar")
    assert ("npm_config_registry", "https://x") in npm.assignments
    assert ("PIP_INDEX_URL", "https://y") not in npm.assignments
    assert ("PIP_INDEX_URL", "https://y") in pip.assignments
    assert ("npm_config_registry", "https://x") not in pip.assignments


def test_only_config_related_exports_are_kept():
    (request,) = pkg_parse.parse("export junk=1 npm_config_registry=https://x XDG_CONFIG_HOME=/c; npm i foo")
    assert set(request.assignments) == {("npm_config_registry", "https://x"), ("XDG_CONFIG_HOME", "/c")}


def test_every_env_key_the_config_reads_is_kept():
    from sekure.security import registry_config as rc
    keys = (*rc._NPM_ENV, *rc._NPM_TOKEN_ENV, *rc._PYPI_ENV, *rc._PYPI_NO_INDEX_ENV, *rc._NPM_FILE_ENV,
            *rc._PYPI_FILE_ENV, "npm_config_@acme:registry", "yarn_npm_scopes")
    for key in keys:
        assert pkg_parse.config_env(key.upper()) and pkg_parse.config_env(key), key
    assert not pkg_parse.config_env("junk")


def test_repeated_installs_become_one_request():
    requests = pkg_parse.parse("npm i ghostz;" * 50 + "pip install ghostz")
    assert [(r.ecosystem, r.names) for r in requests] == [("npm", ("ghostz",)), ("pypi", ("ghostz",))]


def test_repeated_names_are_deduplicated_before_the_cap():
    (request,) = pkg_parse.parse("npm i " + "a " * 40 + " ".join(f"p{i}" for i in range(15)))
    assert request.names == ("a", *(f"p{i}" for i in range(15)))
    assert not request.unverifiable


def test_runner_options_are_kept_for_registry_checks():
    (request,) = pkg_parse.parse("npm --registry https://r.example exec -- npm i foo")
    assert ("registry", "https://r.example") in request.options


CHDIR_WRAPPERS = ["env -C sub", "env --chdir=sub", "env --chdir sub", "sudo -D sub", "sudo --chdir=sub",
                  "sudo -u bob env -C sub"]
RUNNERS = ["npx --", "npx -y", "npm exec --", "npm x --", "pnpm exec", "corepack", "uv run", "uv run --",
           "poetry run", "pipenv run", "uv run npx --no --"]


@pytest.mark.parametrize("runner", RUNNERS + ["npx -c", "npm exec --call", "pnpm exec --shell-mode", "uv run bash -c"])
@pytest.mark.parametrize("wrapper", CHDIR_WRAPPERS)
def test_a_directory_change_before_a_runner_carries_across(wrapper, runner):
    install = '"npm i internal-b"' if runner.endswith(("-c", "--call", "--shell-mode")) else "npm i internal-b"
    (request,) = pkg_parse.parse(f"{wrapper} {runner} {install}")
    assert request.names == ("internal-b",) and not request.confident, request
    (plain,) = pkg_parse.parse(f"{runner} {install}")
    assert plain.confident or runner.startswith("pipenv"), plain


def nested(levels, innermost, runner="npx -c"):
    command = innermost
    for _ in range(levels):
        command = f"{runner} {shlex.quote(command)}"
    return command


def test_runner_hops_past_the_cap_ask():
    deep = "npx " * (pkg_parse._RUNNER_DEPTH + 1) + "npm i fakepkg"
    (request,) = pkg_parse.parse(deep)
    assert request.names == () and request.unverifiable == ("too deeply nested to check",)
    (request,) = pkg_parse.parse("npx " * pkg_parse._RUNNER_DEPTH + "npm i fakepkg")
    assert request.names == ("fakepkg",)


def test_runner_code_strings_past_the_depth_cap_ask():
    (request,) = pkg_parse.parse(nested(shellparse.MAX_DEPTH + 1, "npm i fakepkg"))
    assert request.unverifiable == ("too deeply nested to check",)
    (request,) = pkg_parse.parse(nested(shellparse.MAX_DEPTH, "npm i fakepkg"))
    assert request.names == ("fakepkg",)
    shells = nested(shellparse.MAX_DEPTH, nested(1, "npm i fakepkg"), runner="sh -c")
    (request,) = pkg_parse.parse(shells)
    assert request.unverifiable == ("too deeply nested to check",)
    (request,) = pkg_parse.parse(nested(shellparse.MAX_DEPTH, "uv run npx -c 'pip install fakepkg'", runner="sh -c"))
    assert (request.ecosystem, request.unverifiable) == ("npm", ("too deeply nested to check",))
