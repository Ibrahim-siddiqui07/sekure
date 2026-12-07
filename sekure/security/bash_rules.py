"""Block-tier Bash detectors. Pure functions: command text in, findings out."""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import rce, shellparse
from .types import Finding

_SYSTEM_DIRS = {"/", "/Users", "/home"}
_NO_NETWORK_DEV = ("null", "zero", "stdout", "stderr", "tty", "fd")
_SENSITIVE_PATHS = re.compile(
    r"\.aws/credentials|\.config/gh/hosts\.yml|(?<![\w-])\.netrc(?![\w-])|\.ssh/id_[\w.-]+|"
    r"(?<![\w.-])\.env(?:\.[\w.-]+)?(?![\w./-])|"
    # a whole credential directory: ~/.ssh, ~/.ssh/, ~/.ssh/*, $HOME/.aws, .gnupg, ~/.config/gh
    r"(?<![\w.-])\.(?:ssh|aws|gnupg|config/gh)/?\*?(?=$|[\s;|&)<>'\"`])"
)
_SAFE_ENV_SUFFIX = re.compile(r"\.env\.(?:example|sample|template|dist|defaults)$")
_IDENTITY_USE = re.compile(r"(?:\s-i\s*|IdentityFile[ =]|--netrc-file[ =])\S+")
_FORK_BOMB = re.compile(
    r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;?\s*:|(?<!\w)(\w{1,64})\s*\(\s*\)\s*\{\s*\1\s*\|\s*\1\s*&\s*\}"
)
_RAW_DISK = re.compile(r"/dev/(?:sd|hd|vd|nvme|disk|rdisk|mmcblk)")
_DD_OF = re.compile(r"\bof=/dev/(?!(?:" + "|".join(_NO_NETWORK_DEV) + r")(?:\W|$))")
_PUSH_REFSPEC = re.compile(r"^\+?(?:[^:]+:)?(?:refs/heads/)?(?:main|master)$")
_WORLD_WRITABLE = {"777", "0777", "a+rwx", "ugo+rwx", "a=rwx"}
_NETWORK_SENDERS = frozenset({"curl", "wget", "nc", "ncat", "netcat", "socat"})
_COPY_SENDERS = frozenset({"scp", "sftp", "rsync", "ssh"})
_KEYCHAIN_READS = frozenset({"find-generic-password", "find-internet-password"})

def check(command: str, cwd: Path) -> list[Finding]:
    """All block-tier findings for one Bash command."""
    command, foreign = shellparse.split_heredocs(command)
    findings: list[Finding] = []
    for words in shellparse.commands(command):
        findings.extend(_check_words(words, cwd))
    findings.extend(_check_text(command, foreign))
    findings.extend(_check_exfil(command))
    return _dedupe(findings)


def _dedupe(findings: list[Finding]) -> list[Finding]:
    seen: set[str] = set()
    return [f for f in findings if not (f.rule_id in seen or seen.add(f.rule_id))]


def _check_words(words: list[str], cwd: Path) -> list[Finding]:
    name = shellparse.name(words)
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


def _home() -> str:
    return os.path.normpath(str(Path.home()))


def _is_catastrophic(token: str, cwd: Path, home: str | None = None) -> bool:
    base = token.rstrip("/") or "/"
    glob = base.endswith("/*")
    if glob:
        base = base[:-2] or "/"
    if all(part == ".." for part in base.split("/")):
        return not glob
    if base == ".":
        return not glob and (cwd / ".git").exists()
    home = home or _home()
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
    home = _home()
    if recursive and any(_is_catastrophic(t, cwd, home) for t in targets):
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


def _check_text(command: str, foreign: tuple[str, ...] = ()) -> list[Finding]:
    out: list[Finding] = []
    if _has_fork_bomb(command, 0):
        out.append(Finding("bash.fork-bomb", "fork bomb", "do not run this"))
    if _writes_raw_disk(command):
        out.append(Finding("bash.destructive-disk", "redirects output onto a raw disk device", "write to a file instead"))
    if rce.is_rce(command) or any(rce.is_foreign_rce(body) for body in foreign):
        out.append(Finding("bash.rce-pipe", "runs downloaded or encoded code without review",
                           "download to a file, read it, then run it"))
    return out


def _has_fork_bomb(command: str, depth: int) -> bool:
    if _FORK_BOMB.search(shellparse.plain_text(command)):
        return True
    if depth >= shellparse.MAX_DEPTH:
        return False
    return any(_has_fork_bomb(script, depth + 1)
               for cmd in shellparse.walk(shellparse.parse(command)) for script in shellparse.scripts(cmd))


def _writes_raw_disk(command: str) -> bool:
    return any(">" in op and _RAW_DISK.match(target)
               for cmd in shellparse.walk(shellparse.parse(command)) for op, target in cmd.redirs)


_EXFIL_HINTS = (".aws", ".config/gh", ".netrc", ".ssh", ".env", ".gnupg", "security")


def _check_exfil(command: str) -> list[Finding]:
    found: list[Finding] = []
    text = shellparse.words_text(command)
    if not any(h in text for h in _EXFIL_HINTS):
        return found
    for pipe in shellparse.parse(command):
        cmds = list(shellparse.pipeline_commands(pipe))
        text = _IDENTITY_USE.sub(" ", " " + " ".join(_all_words(cmds)))
        strong, env = _sensitive_kinds(text, cmds)
        if not (strong or env):
            continue
        sender = _sender_kind(text, cmds)
        if sender and (strong or sender == "network"):
            return [Finding("bash.cred-exfil", "reads credentials and sends them over the network in one command",
                            "do not pipe secrets to the network; use the provider's own CLI login")]
        if sender:  # a .env copied with scp/rsync/ssh: usually a deploy, so ask rather than block
            found = [Finding("ask.env-transfer", "copies a .env file to another host", "confirm the destination and that the file holds only what the server needs")]
    return found


_SSH_ARG_FLAGS = "BbcDEeFIiJLlmOoPpQRSWw"


def _local_words(cmd: shellparse.Command) -> list[str]:
    """Words naming local files. For ssh, the remote command after the host reads the remote machine, not this one."""
    if cmd.tool != "ssh":
        return cmd.words
    skip = len(cmd.words) - len(cmd.argv) + 1
    i = skip
    while i < len(cmd.words) and cmd.words[i].startswith("-"):
        word = cmd.words[i]
        i += 1
        if len(word) == 2 and word[1] in _SSH_ARG_FLAGS:
            i += 1
    return cmd.words[: i + 1]  # options and the host; the rest runs remotely


def _all_words(cmds: list[shellparse.Command]) -> list[str]:
    words: list[str] = []
    for cmd in cmds:
        words.extend(w for w in _local_words(cmd) if w != shellparse.SUB)
        words.extend(t for _, t in cmd.redirs if t != shellparse.SUB)
    return words


def _reads_keychain(cmds: list[shellparse.Command]) -> bool:
    for cmd in cmds:
        words = cmd.argv
        if cmd.tool != "security" or len(words) < 2:
            continue
        if words[1] == "dump-keychain":
            return True
        if words[1] in _KEYCHAIN_READS and any(set(shellparse._short_flags(w)) & {"w", "g"} for w in words[2:]):
            return True
    return False


def _sensitive_kinds(text: str, cmds: list[shellparse.Command]) -> tuple[bool, bool]:
    """(has a credential file or keychain read, has a .env file)."""
    strong = _reads_keychain(cmds)
    env = False
    for match in _SENSITIVE_PATHS.finditer(text):
        found = match.group(0)
        if found.endswith(".pub") or _SAFE_ENV_SUFFIX.search(found):
            continue
        if found.split("/")[-1].startswith(".env"):
            env = True
        else:
            strong = True
    return strong, env


def _sender_kind(text: str, cmds: list[shellparse.Command]) -> str:
    """"network" (curl, wget, nc, /dev/tcp), "copy" (scp, rsync, ssh, sftp) or "" when there is no sender command."""
    if "/dev/tcp/" in text or "/dev/udp/" in text:
        return "network"
    names = {c.tool for c in cmds}
    if names & _NETWORK_SENDERS:
        return "network"
    return "copy" if names & _COPY_SENDERS else ""
