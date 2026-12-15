"""Deterministic task profiles. Budgets limit Owlog context, not model reasoning."""

from __future__ import annotations

from dataclasses import dataclass

from owlog.errors import Exit, OwlogError
from owlog.policy import hit


@dataclass(frozen=True)
class Profile:
    name: str
    retrieve: bool
    budget_chars: int
    max_records: int
    priority: str
    categories: tuple[str, ...]
    code: bool


def _profile(
    name: str,
    retrieve: bool,
    budget: int,
    records: int,
    priority: str,
    categories: tuple[str, ...],
    code: bool,
) -> Profile:
    return Profile(name, retrieve, budget, records, priority, categories, code)


PROFILES: dict[str, Profile] = {
    "minimal": _profile("minimal", False, 0, 0, "none", (), False),
    "bugfix": _profile("bugfix", True, 900, 3, "bugs,constraints", ("bug", "constraint", "decision"), True),
    "feature": _profile(
        "feature", True, 1400, 4, "decisions,constraints", ("decision", "constraint", "fact"), True
    ),
    "resume": _profile(
        "resume", True, 1600, 4, "checkpoints,decisions", ("checkpoint", "decision", "constraint"), False
    ),
    "architecture": _profile(
        "architecture",
        True,
        2000,
        5,
        "decisions,constraints",
        ("decision", "constraint", "checkpoint"),
        True,
    ),
    "research": _profile("research", True, 1800, 4, "facts,decisions", ("fact", "decision", "question"), True),
    "audit": _profile("audit", True, 1600, 5, "constraints,decisions", ("decision", "constraint", "checkpoint"), False),
}

# First match wins. Formatting words are not listed, so they stay on minimal.
_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("resume", ("resume", "resuming")),
    ("audit", ("audit",)),
    ("research", ("research",)),
    ("bugfix", ("bug", "issue")),
    ("feature", ("feature", "implement")),
    ("architecture", ("architecture",)),
    ("resume", ("phase", "decision", "constraint", "unfamiliar")),
)


def names() -> tuple[str, ...]:
    return tuple(PROFILES)


def by_name(name: str) -> Profile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise OwlogError(Exit.USAGE, "Unknown context profile.") from exc


def select_profile(task: str) -> Profile:
    folded = task.casefold()
    for name, words in _RULES:
        if any(hit(folded, word) for word in words):
            return PROFILES[name]
    return PROFILES["minimal"]
