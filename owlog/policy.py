"""Keyword hints for when an agent should read or write project memory. This does not open the store."""

from __future__ import annotations

import re

_RETRIEVE = (
    "architecture",
    "decision",
    "constraint",
    "phase",
    "bug",
    "issue",
    "resume",
    "resuming",
    "unfamiliar",
)
_SKIP = (
    "format",
    "indent",
    "whitespace",
    "typo",
    "calculate",
    "already in context",
    "already recalled",
)
_SAVE = (
    "approved",
    "verified fix",
    "verified bug",
    "completed phase",
    "finished phase",
    "durable constraint",
    "durable finding",
    "direction change",
)


def hit(text: str, needle: str) -> bool:
    """Word-boundary match. `text` may be any case."""
    return _hit(text.casefold(), needle)


def advise(task: str) -> tuple[bool, bool, str]:
    """Return retrieve, save, and a one-line reason. Retrieve wins over a skip word."""
    folded = task.casefold()
    retrieve_hit = any(_hit(folded, word) for word in _RETRIEVE)
    skip_hit = any(_hit(folded, word) for word in _SKIP)
    save_hit = any(_hit(folded, word) for word in _SAVE)
    if retrieve_hit:
        reason = "The task depends on a project decision, constraint, bug, phase, or unfamiliar fact."
        return True, save_hit, reason
    if skip_hit:
        return False, save_hit, "The task is formatting, a calculation, or already in context."
    return False, save_hit, "The task does not need project memory."


def _hit(text: str, needle: str) -> bool:
    if " " in needle:
        return re.search(rf"\b{re.escape(needle)}\b", text) is not None
    return re.search(rf"\b{re.escape(needle)}", text) is not None
