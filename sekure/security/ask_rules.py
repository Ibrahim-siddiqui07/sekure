"""Ask-tier detectors: agent-config edits, extension installs, sudo. The user decides each time."""
from __future__ import annotations

import os
import re

from . import shellparse
from .types import Finding

_CONFIG_PATH = re.compile(
    r"(?:^|/)(?:\.claude/(?:settings\.json|settings\.local\.json|hooks/.+)|\.mcp\.json|\.github/workflows/[^/]+|hooks/hooks\.json)$"
)
_CONFIG_MENTION = re.compile(r"\.claude/(?:settings(?:\.local)?\.json|hooks/)|\.mcp\.json|\.github/workflows/|hooks/hooks\.json")
_WRITES = re.compile(r">|(?<![\w-])(?:tee|mv|cp|install|ln|truncate)(?![\w-])|\bsed\s+(?:-\w*\s+)*-i|\bperl\s+-\w*i")
_INSTALLS = (
    re.compile(r"^claude\s+plugins?\s+(?:install|marketplace\s+add)\b"),
    re.compile(r"^claude\s+mcp\s+add\b"),
    re.compile(r"^npx\s+(?:-\S+\s+)*skills(?:@\S+)?\s+add\b"),
    re.compile(r"^gemini\s+extensions?\s+install\b"),
)


def check_path(path: str) -> list[Finding]:
    normalized = os.path.normpath(path.replace("\\", "/")).replace("\\", "/")
    if _CONFIG_PATH.search(normalized):
        return [Finding("ask.agent-config", "edits agent, hook, MCP or CI configuration",
                        "these files run code or grant permissions; review the change before approving")]
    return []


def check_bash(command: str) -> list[Finding]:
    out: list[Finding] = []
    for statement in shellparse.split_statements(command):
        if _CONFIG_MENTION.search(statement) and _WRITES.search(statement):
            out.append(Finding("ask.agent-config", "shell command writes agent, hook, MCP or CI configuration",
                               "these files run code or grant permissions; review the change before approving"))
            break
    for words in _words(command):
        flat = " ".join(words)
        if any(p.match(flat) for p in _INSTALLS):
            out.append(Finding("ask.extension-install", "installs an agent extension that can run code",
                               "scan it first: `skillspector scan <path> --no-llm`"))
            break
    if any(raw and os.path.basename(raw[0]) == "sudo" for raw in _raw_words(command)):
        out.append(Finding("ask.sudo", "runs a command as root", "confirm the command needs root"))
    return out


def _raw_words(command: str) -> list[list[str]]:
    return [shellparse.tokens(seg) for st in shellparse.split_statements(command) for seg in shellparse.split_pipeline(st)]


def _words(command: str) -> list[list[str]]:
    return shellparse.commands(command)
