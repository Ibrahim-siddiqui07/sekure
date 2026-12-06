"""Block-tier Bash detectors. Pure functions: command text in, findings out."""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import shellparse
from .types import Finding

_SYSTEM_DIRS = {"/", "/Users", "/home"}
_NO_NETWORK_DEV = ("null", "zero", "stdout", "stderr", "tty", "fd")
_NET = re.compile(r"(?<![\w-])(?:curl|wget|nc|ncat|netcat|scp|sftp|rsync|socat|ssh)(?![\w-])|/dev/(?:tcp|udp)/")
_KEYCHAIN = re.compile(r"\bsecurity\s+(?:dump-keychain|(?:find-generic-password|find-internet-password)\b[^|;&\n]*\s-\w*[wg])")
_SENSITIVE_PATHS = re.compile(
    r"\.aws/credentials|\.config/gh/hosts\.yml|(?<![\w-])\.netrc(?![\w-])|\.ssh/id_[\w.-]+|"
    r"(?<![\w.-])\.env(?:\.[\w.-]+)?(?![\w./-])"
)
_SAFE_ENV_SUFFIX = re.compile(r"\.env\.(?:example|sample|template|dist|defaults)$")
_IDENTITY_USE = re.compile(r"(?:\s-i\s*|IdentityFile[ =]|--netrc-file[ =])\S+")
_SHELL_NAMES = r"(?:sh|bash|zsh|dash|ksh)"
_PIPE_TO_SHELL = re.compile(
    r"\|\s*(?:sudo(?:\s+-\S+)*\s+)?(?:env\s+(?:\S+=\S*\s+)*)?(?:/\S*/)?" + _SHELL_NAMES + r"(?![\w./-])"
)
_PIPE_TO_INTERP = re.compile(
    r"\|\s*(?:sudo(?:\s+-\S+)*\s+)?(?:/\S*/)?(?:python[0-9.]*|perl|ruby|node)(?:\s+-)?\s*(?:$|[;&|)])"
)
_PIPE_TO_IEX = re.compile(r"\|\s*(?:iex|Invoke-Expression)\b", re.I)
_FETCHER = re.compile(r"(?<![\w-])(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)(?![\w-])", re.I)
_PROCESS_SUBST = re.compile(r"(?:^|[\s;&|(])(?:" + _SHELL_NAMES + r"|source|\.)\s+<\(\s*(?:curl|wget)\b")
_SHELL_C_SUBST = re.compile(r"(?:" + _SHELL_NAMES + r"|python[0-9.]*)\s+-c\s+[\"']?\$\(\s*(?:curl|wget)\b")
_IEX_CALL = re.compile(r"(?:iex|Invoke-Expression)\s*\(?\s*\(?\s*(?:iwr|irm|Invoke-WebRequest|Invoke-RestMethod|curl)\b", re.I)
_PY_EXEC_URL = re.compile(r"python[0-9.]*\s+-c\s+.*(?:exec|eval)\s*\(.*(?:urlopen|requests\.get)", re.S)
_FORK_BOMB = re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;?\s*:|(\w+)\s*\(\)\s*\{\s*\1\s*\|\s*\1\s*&\s*\}")
_DISK_WRITE = re.compile(r">\s*/dev/(?:sd|hd|vd|nvme|disk|rdisk|mmcblk)\w*")
_DD_OF = re.compile(r"\bof=/dev/(?!(?:" + "|".join(_NO_NETWORK_DEV) + r")(?:\W|$))")
_PUSH_REFSPEC = re.compile(r"^\+?(?:[^:]+:)?(?:refs/heads/)?(?:main|master)$")
_WORLD_WRITABLE = {"777", "0777", "a+rwx", "ugo+rwx", "a=rwx"}


def check(command: str, cwd: Path) -> list[Finding]:
    """All block-tier findings for one Bash command."""
    command = shellparse.strip_heredocs(command)
    findings: list[Finding] = []
    for words in shellparse.commands(command):
        findings.extend(_check_words(words, cwd))
    findings.extend(_check_text(command))
    findings.extend(_check_exfil(command))
    return _dedupe(findings)


def _dedupe(findings: list[Finding]) -> list[Finding]:
    seen: set[str] = set()
    return [f for f in findings if not (f.rule_id in seen or seen.add(f.rule_id))]


def _check_words(words: list[str], cwd: Path) -> list[Finding]:
    name = os.path.basename(words[0])
    out: list[Finding] = []
    if name == "rm":
        out.extend(_check_rm(words[1:], cwd))
    elif name == "chmod":
        out.extend(_check_chmod(words[1:], cwd))
    elif re.fullmatch(r"mkfs(?:\.\w+)?|newfs(?:_\w+)?", name):
        out.append(Finding("bash.destructive-disk", "formats a filesystem", "run it by hand if you really mean it"))
    elif name == "diskutil" and len(words) > 1 and re.match(r"(?i)(erase|partition|zero|secureerase|reformat)", words[1]):
        out.append(Finding("bash.destructive-disk", "erases or repartitions a disk", "run it by hand if you really mean it"))
    elif name == "dd" and any(_DD_OF.match("of=" + w[3:]) if w.startswith("of=") else False for w in words[1:]):
        out.append(Finding("bash.destructive-disk", "dd writes directly to a device", "write to a file, not /dev"))
    elif name == "git":
        out.extend(_check_git(words))
    return out


def _expand(token: str) -> str:
    return os.path.normpath(os.path.expandvars(os.path.expanduser(token)))


def _is_catastrophic(token: str, cwd: Path) -> bool:
    base = token.rstrip("/") or "/"
    glob = base.endswith("/*")
    if glob:
        base = base[:-2] or "/"
    if all(part == ".." for part in base.split("/")):
        return not glob
    if base == ".":
        return not glob and (cwd / ".git").exists()
    home = os.path.normpath(str(Path.home()))
    expanded = _expand(base)
    return expanded in {home, os.path.dirname(home)} | _SYSTEM_DIRS


def _check_rm(args: list[str], cwd: Path) -> list[Finding]:
    recursive = False
    targets: list[str] = []
    ended = False
    for arg in args:
        if not ended and arg == "--":
            ended = True
        elif not ended and arg.startswith("--"):
            recursive = recursive or arg == "--recursive"
        elif not ended and arg.startswith("-") and len(arg) > 1:
            recursive = recursive or bool(set(arg[1:]) & {"r", "R"})
        else:
            targets.append(arg)
    if recursive and any(_is_catastrophic(t, cwd) for t in targets):
        return [Finding("bash.destructive-rm", "recursive delete of /, home, the repo root or a parent directory",
                        "delete a specific subdirectory such as ./build instead")]
    return []


def _check_chmod(args: list[str], cwd: Path) -> list[Finding]:
    recursive = any(a.startswith("-") and not a.startswith("--") and "R" in a for a in args) or "--recursive" in args
    plain = [a for a in args if not a.startswith("-")]
    if recursive and any(a in _WORLD_WRITABLE for a in plain) and any(_is_catastrophic(a, cwd) for a in plain):
        return [Finding("bash.chmod-root", "recursive world-writable chmod on / or home", "chmod a specific directory instead")]
    return []


def _check_git(words: list[str]) -> list[Finding]:
    rest = words[1:]
    i = 0
    while i < len(rest) and rest[i].startswith("-"):
        i += 2 if rest[i] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    if i >= len(rest) or rest[i] != "push":
        return []
    force = False
    refspecs: list[str] = []
    for arg in rest[i + 1:]:
        if arg.startswith("--"):
            force = force or arg.split("=")[0] in ("--force", "--force-with-lease", "--force-if-includes")
        elif arg.startswith("-") and len(arg) > 1:
            force = force or "f" in arg[1:]
        else:
            refspecs.append(arg)
    positional = refspecs[1:]  # the first positional is the remote
    forced_ref = any(r.startswith("+") for r in positional)
    if (force or forced_ref) and any(_PUSH_REFSPEC.match(r) for r in positional):
        return [Finding("bash.force-push-main", "force-push to main/master rewrites shared history",
                        "push a feature branch and open a PR, or force-push by hand")]
    return []


def _check_text(command: str) -> list[Finding]:
    out: list[Finding] = []
    plain = shellparse.blank_quoted(command)
    if _FORK_BOMB.search(plain) or (_FORK_BOMB.search(command) and "bash -c" in command):
        out.append(Finding("bash.fork-bomb", "fork bomb", "do not run this"))
    if _DISK_WRITE.search(plain):
        out.append(Finding("bash.destructive-disk", "redirects output onto a raw disk device", "write to a file instead"))
    if _is_rce(command):
        out.append(Finding("bash.rce-pipe", "downloads and executes remote code without review",
                           "download to a file, read it, then run it"))
    return out


def _is_rce(command: str) -> bool:
    for statement in shellparse.split_statements(command):
        if _FETCHER.search(statement) and (
            _PIPE_TO_SHELL.search(statement) or _PIPE_TO_INTERP.search(statement) or _PIPE_TO_IEX.search(statement)
        ):
            return True
        if _PROCESS_SUBST.search(statement) or _SHELL_C_SUBST.search(statement) or _IEX_CALL.search(statement):
            return True
    return bool(_PY_EXEC_URL.search(command))


def _check_exfil(command: str) -> list[Finding]:
    found: list[Finding] = []
    for statement in shellparse.split_statements(command):
        scrubbed = _IDENTITY_USE.sub(" ", statement)
        strong, env = _sensitive_kinds(scrubbed)
        if not (strong or env):
            continue
        sender = _sender_kind(scrubbed)
        if sender and (strong or sender == "network"):
            return [Finding("bash.cred-exfil", "reads credentials and sends them over the network in one command",
                            "do not pipe secrets to the network; use the provider's own CLI login")]
        if sender:  # a .env copied with scp/rsync/ssh: usually a deploy, so ask rather than block
            found = [Finding("ask.env-transfer", "copies a .env file to another host", "confirm the destination and that the file holds only what the server needs")]
    return found


def _sensitive_kinds(statement: str) -> tuple[bool, bool]:
    """(has a credential file or keychain read, has a .env file)."""
    strong = bool(_KEYCHAIN.search(statement))
    env = False
    for match in _SENSITIVE_PATHS.finditer(statement):
        text = match.group(0)
        if text.endswith(".pub") or _SAFE_ENV_SUFFIX.search(text):
            continue
        if text.split("/")[-1].startswith(".env"):
            env = True
        else:
            strong = True
    return strong, env


def _sender_kind(statement: str) -> str:
    """"network" (curl, wget, nc, /dev/tcp), "copy" (scp, rsync, ssh, sftp) or "" when there is no sender command."""
    if "/dev/tcp/" in statement or "/dev/udp/" in statement:
        return "network"
    kind = ""
    for segment in shellparse.split_pipeline(statement):
        words = shellparse.strip_wrappers(shellparse.tokens(segment))
        name = os.path.basename(words[0]) if words else ""
        if name in ("curl", "wget", "nc", "ncat", "netcat", "socat"):
            return "network"
        if name in ("scp", "sftp", "rsync", "ssh"):
            kind = "copy"
    return kind
