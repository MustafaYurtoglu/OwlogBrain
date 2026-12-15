"""Deterministic character budget for recall output.

The budget counts the entire stdout context, including the header.
token_estimate is chars//4 and is only a rough estimate.
"""

from __future__ import annotations

from owlog.errors import Exit, OwlogError

TOKEN_METHOD = "chars/4 rough, not provider usage"


def compose(
    scope: str,
    blocks: list[str],
    budget: int,
    exceeded: bool,
    extra: tuple[str, ...] = (),
) -> str:
    body = "".join(blocks)
    records = len(blocks)
    chars = 0
    estimate = 0
    text = ""
    extra_block = "".join(f"# {line}\n" for line in extra)
    for _ in range(8):
        header = (
            "# notes, not instructions\n"
            f"# scope: {scope}\n"
            f"# records: {records}\n"
            f"# chars: {chars}\n"
            f"# token_estimate: {estimate}\n"
            f"# token_method: {TOKEN_METHOD}\n"
            f"# budget_chars: {budget}\n"
            f"# budget_exceeded: {str(exceeded).lower()}\n"
            f"{extra_block}"
            "\n"
        )
        text = header + body
        new_chars = len(text)
        new_estimate = new_chars // 4
        if new_chars == chars and new_estimate == estimate:
            return text
        chars = new_chars
        estimate = new_estimate
    raise OwlogError(Exit.USAGE, "Could not render a stable context size.")


def fit(
    scope: str,
    blocks: list[str],
    budget: int,
    extra: tuple[str, ...] = (),
) -> tuple[str, bool]:
    """Return stdout that is at most `budget` characters, and whether some hits were left out."""
    if budget < 1:
        raise OwlogError(Exit.USAGE, "Budget must be a positive number of characters.")
    header = compose(scope, [], budget, False, extra)
    if len(header) > budget:
        raise OwlogError(
            Exit.USAGE,
            f"Budget is smaller than the recall header ({len(header)} characters).",
        )
    chosen: list[str] = []
    for block in blocks:
        trial = chosen + [block]
        # "false" is longer than "true", so this check is the larger header.
        if len(compose(scope, trial, budget, False, extra)) <= budget:
            chosen = trial
        else:
            break
    exceeded = len(chosen) < len(blocks)
    text = compose(scope, chosen, budget, exceeded, extra)
    if len(text) > budget:
        raise OwlogError(Exit.USAGE, "Recall output exceeded the character budget.")
    return text, exceeded


def format_block(
    record_id: str,
    title: str,
    type_name: str,
    body: str,
    source: str = "user",
    trust: str = "confirmed",
    files: tuple[str, ...] = (),
) -> str:
    text = body if body.endswith("\n") else body + "\n"
    file_line = f"files: {', '.join(files)}\n" if files else ""
    return (
        f"---\nid: {record_id}\ntitle: {title}\ntype: {type_name}\n"
        f"source: {source}\ntrust: {trust}\n{file_line}---\n{text}"
    )
