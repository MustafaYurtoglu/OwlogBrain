"""Canonical Markdown records. A small writer-owned frontmatter subset, not full YAML."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from owlog.errors import Exit, OwlogError
from owlog.platform_compat import validate_relative_path
from owlog.security import (
    MAX_BODY_CHARS,
    MAX_TITLE_CHARS,
    RECORD_ID_RE,
    require_record_id,
)

TYPES = ("preference", "decision", "fact", "checkpoint", "question")
SCOPES = ("global", "project")
KEYS = (
    "id",
    "type",
    "scope",
    "title",
    "created",
    "updated",
    "source",
    "trust",
    "tags",
    "supersedes",
    "valid_to",
    "content_hash",
)
OPTIONAL_KEYS = ("files",)
ALLOWED_KEYS = KEYS + OPTIONAL_KEYS
_STAMP = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_TAG = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_FILE_REF = re.compile(r"^[A-Za-z0-9._/@+-]{1,200}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class Record:
    id: str
    type: str
    scope: str
    title: str
    created: str
    updated: str
    source: str
    trust: str
    tags: tuple[str, ...]
    supersedes: tuple[str, ...]
    valid_to: str | None
    content_hash: str
    body: str
    files: tuple[str, ...] = ()

    def with_valid_to(self, stamp: str) -> Record:
        return Record(
            id=self.id,
            type=self.type,
            scope=self.scope,
            title=self.title,
            created=self.created,
            updated=stamp,
            source=self.source,
            trust=self.trust,
            tags=self.tags,
            supersedes=self.supersedes,
            valid_to=stamp,
            content_hash=self.content_hash,
            body=self.body,
            files=self.files,
        )


def normalize_body(body: str) -> str:
    return _WS.sub(" ", body.strip()).casefold()


def content_hash(body: str) -> str:
    return hashlib.sha256(normalize_body(body).encode("utf-8")).hexdigest()


def validate_new(title: str, body: str, type_name: str, tags: list[str]) -> None:
    if type_name not in TYPES:
        raise OwlogError(Exit.USAGE, "Type must be preference, decision, fact, checkpoint, or question.")
    if not title or len(title) > MAX_TITLE_CHARS or "\n" in title or "\r" in title:
        raise OwlogError(Exit.USAGE, "Title must be one non-empty line of at most 200 characters.")
    if not body.strip():
        raise OwlogError(Exit.USAGE, "Memory text is empty.")
    if len(body) > MAX_BODY_CHARS:
        raise OwlogError(Exit.USAGE, "Memory text is longer than 100000 characters.")
    if len(tags) > 16:
        raise OwlogError(Exit.USAGE, "At most 16 tags.")
    for tag in tags:
        if not _TAG.fullmatch(tag):
            raise OwlogError(Exit.USAGE, "A tag must be 1-32 letters, digits, underscores, or hyphens.")


def render(record: Record) -> str:
    lines = [
        "---",
        f"id: {record.id}",
        f"type: {record.type}",
        f"scope: {record.scope}",
        f"title: {_quote(record.title)}",
        f"created: {record.created}",
        f"updated: {record.updated}",
        f"source: {record.source}",
        f"trust: {record.trust}",
        "tags: [" + ", ".join(record.tags) + "]",
    ]
    if record.files:
        lines.append("files: [" + ", ".join(record.files) + "]")
    lines.extend(
        [
            "supersedes: [" + ", ".join(record.supersedes) + "]",
            "valid_to: " + ("null" if record.valid_to is None else record.valid_to),
            f"content_hash: {record.content_hash}",
            "---",
            record.body if record.body.endswith("\n") else record.body + "\n",
        ]
    )
    return "\n".join(lines)


def parse(text: str) -> Record | None:
    """Return a record, or None when the file is not Owlog's schema."""
    if text.startswith("\ufeff") or not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None
    raw = text[4:end]
    body = text[end + 5 :]
    fields: dict[str, str] = {}
    for line in raw.split("\n"):
        if line == "":
            continue
        if ":" not in line:
            return None
        key, value = line.split(":", 1)
        if key not in ALLOWED_KEYS or key in fields:
            return None
        fields[key] = value[1:] if value.startswith(" ") else value
    if not set(KEYS).issubset(fields):
        return None
    try:
        title = _unquote(fields["title"])
        tags = _flow(fields["tags"])
        files = _flow(fields["files"]) if "files" in fields else []
        supersedes = _flow(fields["supersedes"])
        valid = fields["valid_to"]
        valid_to = None if valid == "null" else valid
    except ValueError:
        return None
    record = Record(
        id=fields["id"],
        type=fields["type"],
        scope=fields["scope"],
        title=title,
        created=fields["created"],
        updated=fields["updated"],
        source=fields["source"],
        trust=fields["trust"],
        tags=tuple(tags),
        supersedes=tuple(supersedes),
        valid_to=valid_to,
        content_hash=fields["content_hash"],
        body=body,
        files=tuple(files),
    )
    if not _structurally_valid(record):
        return None
    return record


def _safe_file_ref(item: str) -> bool:
    if not _FILE_REF.fullmatch(item):
        return False
    parts = validate_relative_path(item)
    if parts is None:
        return False
    if any(part in {".owlog", ".git"} for part in parts):
        return False
    return True


def _structurally_valid(record: Record) -> bool:
    if not RECORD_ID_RE.fullmatch(record.id):
        return False
    if record.type not in TYPES or record.scope not in SCOPES:
        return False
    if not _accepted_pair(record.source, record.trust):
        return False
    if not _STAMP.fullmatch(record.created) or not _STAMP.fullmatch(record.updated):
        return False
    if record.valid_to is not None and not _STAMP.fullmatch(record.valid_to):
        return False
    if not _HASH.fullmatch(record.content_hash):
        return False
    if any(not _TAG.fullmatch(tag) for tag in record.tags):
        return False
    if len(record.files) > 16 or any(not _safe_file_ref(item) for item in record.files):
        return False
    if record.files and record.scope != "project":
        return False
    if len(record.supersedes) > 1:
        return False
    if any(not RECORD_ID_RE.fullmatch(item) for item in record.supersedes):
        return False
    if "\n" in record.title or record.title == "":
        return False
    return True


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _unquote(value: str) -> str:
    if len(value) < 2 or not value.startswith('"') or not value.endswith('"'):
        raise ValueError("title")
    inner = value[1:-1]
    if "\\" not in inner:
        return inner
    out: list[str] = []
    escaped = False
    for char in inner:
        if escaped:
            if char not in {'\\', '"'}:
                raise ValueError("escape")
            out.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        else:
            out.append(char)
    if escaped:
        raise ValueError("escape")
    return "".join(out)


def _flow(value: str) -> list[str]:
    if not value.startswith("[") or not value.endswith("]"):
        raise ValueError("list")
    inner = value[1:-1].strip()
    if inner == "":
        return []
    parts = [part.strip() for part in inner.split(",")]
    if any(part == "" for part in parts):
        raise ValueError("list")
    return parts


def accepted_provenance(source: str) -> tuple[str, str]:
    """Map a writer to the only source/trust pair Phase 3 stores.

    Existing files stay `user` / `confirmed`. Nothing rewrites them.
    """
    if source == "user":
        return "user", "confirmed"
    if source == "agent":
        return "agent", "observed"
    raise OwlogError(Exit.USAGE, "Source must be user or agent.")


def _accepted_pair(source: str, trust: str) -> bool:
    return (source, trust) in {("user", "confirmed"), ("agent", "observed")}


def make_record(
    *,
    record_id: str,
    type_name: str,
    scope: str,
    title: str,
    body: str,
    tags: list[str],
    supersedes: list[str],
    stamp: str,
    source: str = "user",
    files: list[str] | tuple[str, ...] = (),
) -> Record:
    require_record_id(record_id)
    stored_source, trust = accepted_provenance(source)
    return Record(
        id=record_id,
        type=type_name,
        scope=scope,
        title=title,
        created=stamp,
        updated=stamp,
        source=stored_source,
        trust=trust,
        tags=tuple(tags),
        supersedes=tuple(supersedes),
        valid_to=None,
        content_hash=content_hash(body),
        body=body if body.endswith("\n") else body + "\n",
        files=tuple(files),
    )
