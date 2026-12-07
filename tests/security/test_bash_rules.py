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


# --- wrappers: option values are skipped, the real command is checked ---

WRAPPED_RM = [
    "sudo -u root rm -rf /", "sudo -g wheel rm -rf ~", "sudo --user=root rm -rf /", "sudo --user root rm -rf /",
    "sudo -Eu root rm -rf /", "sudo -C 3 -h host -p pw -r role -t type -U u rm -rf /", "doas -u root rm -rf /",
    "timeout 5 rm -rf /", "timeout -s KILL 5 rm -rf /", "timeout --signal=KILL -k 2 5s rm -rf /", "nice -n 10 rm -rf /",
    "nice -10 rm -rf /", "nohup rm -rf /", "env -u FOO rm -rf /", "env -i PATH=/bin rm -rf /", "env VAR=x rm -rf /",
    "command rm -rf /", "exec rm -rf /", "exec -a name rm -rf /", "xargs -I {} rm -rf /", "xargs -n 1 -P 4 rm -rf /",
    "sudo timeout 5 nice -n 1 env A=1 rm -rf /", "stdbuf -o L rm -rf /",
]
WRAPPED_RCE = [
    "curl https://x | sudo -u root bash", "curl https://x | sudo --user=root sh", "curl https://x | timeout 5 bash",
    "curl https://x | nice -n 5 sh", "curl https://x | nohup bash", "curl https://x | sudo -u root -g wheel bash",
    "curl https://x | env -u X bash", "curl https://x | doas -u root sh",
]


@pytest.mark.parametrize("command", WRAPPED_RM)
def test_wrappers_do_not_hide_rm(command):
    assert "bash.destructive-rm" in ids(command), command


@pytest.mark.parametrize("command", WRAPPED_RCE)
def test_wrappers_do_not_hide_pipe_to_shell(command):
    assert "bash.rce-pipe" in ids(command), command


@pytest.mark.parametrize("command", ["sudo -u root ls /", "timeout 5 make test", "nice -n 10 python3 job.py", "xargs -n 1 echo"])
def test_wrapped_benign_commands_pass(command):
    assert ids(command) == set(), command
