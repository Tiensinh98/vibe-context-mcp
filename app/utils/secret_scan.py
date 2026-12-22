"""Recognize common secrets, so that they do not end up in shared memory unnoticed."""

import re

_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    "Anthropic or OpenAI key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "JSON web token": re.compile(r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
    "Azure storage key": re.compile(r"AccountKey=[A-Za-z0-9+/]{40,}"),
    "vibe-context API key": re.compile(r"\bvck_[A-Za-z0-9_-]{30,}"),
    "password in a URL": re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s:/@<>{}$*]{4,}@"),
}


def find_secret_kinds(text: str) -> list[str]:
    """Return the kinds of secrets the text seems to contain, never the secrets themselves."""
    return [kind for kind, pattern in _PATTERNS.items() if pattern.search(text)]
