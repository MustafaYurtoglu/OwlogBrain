"""Optional local measurements. Provider token use is not recorded here."""

from __future__ import annotations

import json
import os
from pathlib import Path

from owlog.atomic import atomic_write
from owlog.errors import Exit, OwlogError
from owlog.paths import bench_file, context_file
from owlog.platform_compat import is_link_or_reparse, max_rss, open_nofollow_flags, set_fd_mode, write_all
from owlog.security import ensure_memory_home, memory_creation_owner, verify_memory_path


def rss() -> tuple[int | None, str]:
    return max_rss()


def record(home: Path, payload: dict) -> None:
    """Append one JSON object. Caller must not put memory bodies or queries in payload."""
    _record(home, bench_file(home), payload)


def record_context(home: Path, payload: dict) -> None:
    """Append one context measurement. Refuses prompt and memory fields."""
    forbidden = {"query", "body", "prompt", "transcript", "text", "title", "memory"}
    if forbidden & set(payload):
        raise OwlogError(Exit.USAGE, "Context measurements must not store prompts or memory text.")
    _record(home, context_file(home), payload)


@memory_creation_owner()
def _record(home: Path, path: Path, payload: dict) -> None:
    rss_value, unit = rss()
    line = dict(payload)
    line["ru_maxrss"] = "unavailable" if rss_value is None else rss_value
    line["ru_maxrss_unit"] = unit
    line.setdefault("token_method", "chars/4 rough, not provider usage")
    line["provider_input_tokens"] = "unobservable"
    line["provider_output_tokens"] = "unobservable"
    line["cached_tokens"] = "unobservable"
    line["reasoning_tokens"] = "unobservable"
    line["subscription_usage"] = "unobservable"
    ensure_memory_home(home)
    verify_memory_path(home, path)
    encoded = (json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked benchmark log.")
    if path.exists():
        flags = open_nofollow_flags(os.O_APPEND | os.O_CREAT | os.O_WRONLY)
        fd = os.open(path, flags, 0o600)
        try:
            set_fd_mode(fd, 0o600)
            write_all(fd, encoded)
            os.fsync(fd)
        finally:
            os.close(fd)
    else:
        atomic_write(path, encoded, mode=0o600)
