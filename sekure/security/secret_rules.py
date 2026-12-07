"""Block-tier secret detector for content being written. High-confidence provider formats only."""
from __future__ import annotations

import re

from .types import Finding

MAX_SCAN_BYTES = 512 * 1024
_REPEAT = re.compile(r"(.)\1{11,}")
_DIGIT = re.compile(r"\d")
_PUBLISHED_EXAMPLE = "AKIAIOSFODNN7EXAMPLE"
_HINT = "read it from an environment variable or a secret manager instead"

# (rule id, label, pattern, needs a digit, ignore placeholder runs)
_RULES: tuple[tuple[str, str, re.Pattern[str], bool, bool], ...] = (
    ("secret.aws-key", "AWS access key", re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])"), False, False),
    ("secret.github-token", "GitHub token", re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{36,}"), False, True),
    ("secret.anthropic-key", "Anthropic API key", re.compile(r"(?<![\w-])sk-ant-[A-Za-z0-9_-]{20,}"), False, True),
    ("secret.openai-key", "OpenAI API key", re.compile(r"(?<![\w-])sk-(?:proj-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{20,})"), True, True),
    ("secret.stripe-live", "Stripe live key", re.compile(r"(?<![\w-])[sr]k_live_[0-9A-Za-z]{20,}"), False, True),
    ("secret.slack-token", "Slack token", re.compile(r"(?<![\w-])xox[abprs]-[0-9A-Za-z-]{10,}"), True, True),
    ("secret.google-key", "Google API key", re.compile(r"(?<![\w-])AIza[0-9A-Za-z_-]{35}(?![\w-])"), False, True),
    ("secret.private-key", "private key block",
     re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"), False, False),
)


def scan(text: str) -> list[Finding]:
    """One finding per rule that matches in the first 512 KB. Findings never contain the secret."""
    head = text[:MAX_SCAN_BYTES]
    out: list[Finding] = []
    for rule_id, label, pattern, needs_digit, skip_placeholder in _RULES:
        if any(_real(m.group(0), needs_digit, skip_placeholder) for m in pattern.finditer(head)):
            out.append(Finding(rule_id, f"content contains what looks like a {label}", _HINT))
    return out


def _real(value: str, needs_digit: bool, skip_placeholder: bool) -> bool:
    if value == _PUBLISHED_EXAMPLE:
        return False
    if needs_digit and not _DIGIT.search(value):
        return False
    return not (skip_placeholder and _REPEAT.search(value))
