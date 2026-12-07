"""Ask-tier detectors: agent-config edits, extension installs, sudo. The user decides each time."""
from __future__ import annotations

import os
import re

from . import shellparse
from .types import Finding

_CONFIG_MENTION = re.compile(r"\.claude/(?:settings(?:\.local)?\.json|hooks/)|\.mcp\.json|\.github/workflows/|hooks/hooks\.json")
_WRITES = re.compile(r">|(?<![\w-])(?:tee|mv|cp|install|ln|truncate)(?![\w-])|\bsed\s+(?:-\w*\s+)*-i|\bperl\s+-\w*i")
_CONFIG_HINT = "these files run code or grant permissions; review the change before approving"


def _parts(path: str) -> list[str]:
    normalized = os.path.normpath(path.replace("\\", "/")).replace("\\", "/")
    return [p for p in normalized.split("/") if p]


def is_config_path(path: str) -> bool:
    """Agent, hook, MCP or CI configuration. Component checks only (no backtracking regex on untrusted paths)."""
    parts = _parts(path)
    if not parts:
        return False
    last = parts[-1]
    parent = parts[-2] if len(parts) > 1 else ""
    if parent == ".claude" and last in ("settings.json", "settings.local.json"):
        return True
    if any(parts[i] == ".claude" and parts[i + 1] == "hooks" for i in range(len(parts) - 2)):
        return True
    if last == ".mcp.json" or (parent == "hooks" and last == "hooks.json"):
        return True
    return len(parts) > 2 and parts[-3] == ".github" and parent == "workflows"


def check_path(path: str) -> list[Finding]:
    if is_config_path(path):
        return [Finding("ask.agent-config", "edits agent, hook, MCP or CI configuration", _CONFIG_HINT)]
    return []


def check_bash(command: str) -> list[Finding]:
    out: list[Finding] = []
    command = shellparse.strip_heredocs(command)  # heredoc bodies are data unless they feed a shell
    pipelines = shellparse.parse(command)
    for pipe in pipelines:
        text = " ".join(_pipeline_words(pipe))
        if _CONFIG_MENTION.search(text) and _WRITES.search(text):
            out.append(Finding("ask.agent-config", "shell command writes agent, hook, MCP or CI configuration", _CONFIG_HINT))
            break
    if any(_is_install(words) for words in shellparse.commands(command)):
        out.append(Finding("ask.extension-install", "installs an agent extension that can run code",
                           "scan it first: `skillspector scan <path> --no-llm`"))
    if any(_runs_sudo(cmd) for cmd in shellparse.walk(pipelines)):
        out.append(Finding("ask.sudo", "runs a command as root", "confirm the command needs root"))
    return out


def _pipeline_words(pipe: shellparse.Pipeline) -> list[str]:
    words: list[str] = []
    for cmd in shellparse.pipeline_commands(pipe):
        words.extend(cmd.words)
        for op, target in cmd.redirs:
            words.extend((op, target))
    return words


def _runs_sudo(cmd: shellparse.Command) -> bool:
    prefix = cmd.words[: len(cmd.words) - len(cmd.argv)]
    return any(w.rpartition("/")[2].lower() in ("sudo", "doas") for w in prefix)


def _is_install(words: list[str]) -> bool:
    tool = shellparse.name(words)
    args = words[1:]
    if tool == "claude":
        return args[:1] in (["plugin"], ["plugins"]) and (args[1:2] == ["install"] or args[1:3] == ["marketplace", "add"]) \
            or args[:2] == ["mcp", "add"]
    if tool == "npx":
        rest = [a for a in args if not a.startswith("-")]
        return len(rest) > 1 and (rest[0] == "skills" or rest[0].startswith("skills@")) and rest[1] == "add"
    if tool == "gemini":
        return args[:1] in (["extensions"], ["extension"]) and args[1:2] == ["install"]
    return False
