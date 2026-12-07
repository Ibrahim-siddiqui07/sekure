"""Opt-in local false-positive check against your own Claude Code history.

Runs only with SEKURE_REAL_COMMANDS=1. Reads Bash tool_use commands from ~/.claude/projects/*/*.jsonl
(read-only), asserts none is denied, and prints COUNTS ONLY. Commands and package names are never printed or
written, because transcripts may contain secrets.

The package check runs for real here: installs found in the history are looked up on the public registries
(network on), registry config is read from your real home, and the lookup cache stays in the test's temp HOME.
"""
import collections
import json
import os
import pwd
from pathlib import Path

import pytest

from sekure.security import engine

pytestmark = [pytest.mark.skipif(os.environ.get("SEKURE_REAL_COMMANDS") != "1", reason="set SEKURE_REAL_COMMANDS=1 to run"),
              pytest.mark.real_opener]


def real_home() -> Path:
    """The account's home from the passwd database: the test suite points HOME at a temp dir."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def bash_commands():
    for transcript in sorted(real_home().glob(".claude/projects/*/*.jsonl")):
        try:
            lines = transcript.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if '"Bash"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            content = (record.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Bash":
                    command = (block.get("input") or {}).get("command")
                    if isinstance(command, str):
                        yield command, str(record.get("cwd") or ".")


@pytest.fixture(autouse=True)
def real_registry_config(monkeypatch):
    """Your real ~/.npmrc, pip.conf, ... decide whether a registry is custom (HOME stays a temp dir)."""
    from sekure.security import registry_config
    monkeypatch.setattr(registry_config.Registries, "_homes", lambda self: [real_home()])


def pkg_category(decision) -> str:
    """The kind of package ask, without the package name."""
    if decision.rule_id != "ask.pkg-unverified":
        return ""
    reason = decision.reason
    if reason.startswith("cannot check"):
        return "spec (-r/-e/path/url/git)"
    if "was not found on the public" in reason:
        return "404 but " + ("login" if "login" in reason else "workspace" if "workspace" in reason else "parse")
    return "lookup error: " + reason.rpartition(": ")[2].split(" (")[0][:40]


def test_no_real_command_is_denied():
    kinds: collections.Counter[str] = collections.Counter()
    rules: collections.Counter[str] = collections.Counter()
    pkg: collections.Counter[str] = collections.Counter()
    scanned = 0
    for command, cwd in bash_commands():
        decision = engine.evaluate_pre("Bash", {"command": command}, Path(cwd))
        scanned += 1
        kinds[decision.kind] += 1
        if decision.kind != "allow":
            rules[f"{decision.kind}:{decision.rule_id}"] += 1
        if pkg_category(decision):
            pkg[pkg_category(decision)] += 1
    assert scanned > 0, "no Bash commands found in ~/.claude/projects"
    print(f"REAL-COMMANDS scanned={scanned} deny={kinds['deny']} ask={kinds['ask']} allow={kinds['allow']}")
    for rule, count in sorted(rules.items()):
        print(f"REAL-COMMANDS rule {rule} x{count}")
    for category, count in sorted(pkg.items()):
        print(f"REAL-COMMANDS ask.pkg-unverified {category} x{count}")
    # A real `curl | bash` is a true positive, and so is an install of a name the public registry does not have
    # (it failed when it ran): both are reported, not asserted on.
    reported = ("deny:bash.rce-pipe", "deny:pkg.missing")
    unexpected = sum(n for rule, n in rules.items() if rule.startswith("deny:") and rule not in reported)
    assert unexpected == 0, "a real command was denied; see rule ids above (commands are never printed)"
