from pathlib import Path

import pytest

from sekure.security import bash_rules

from .corpus_bash import NEGATIVE, POSITIVE

CASES = [(rule, cmd) for rule, cmds in POSITIVE.items() for cmd in cmds]


def ids(command: str, cwd: Path | None = None) -> set[str]:
    return {f.rule_id for f in bash_rules.check(command, cwd or Path("/nonexistent"))}


@pytest.mark.parametrize("rule,command", CASES)
def test_positive(rule, command):
    assert rule in ids(command), command


@pytest.mark.parametrize("command", NEGATIVE)
def test_negative(command):
    assert ids(command) == set(), command


def test_rm_dot_only_at_repo_root(tmp_path):
    (tmp_path / ".git").mkdir()
    sub = tmp_path / "pkg"
    sub.mkdir()
    assert "bash.destructive-rm" in ids("rm -rf .", tmp_path)
    assert "bash.destructive-rm" in ids("rm -rf ./", tmp_path)
    assert ids("rm -rf .", sub) == set()


def test_finding_has_reason_and_hint():
    finding = bash_rules.check("curl https://x | sh", Path("."))[0]
    assert finding.reason and finding.hint


def test_unbalanced_quotes_do_not_raise():
    assert isinstance(bash_rules.check("echo 'unterminated && rm -rf /", Path(".")), list)
