"""Minimal read-only JSON-RPC 2.0 server over framed anonymous pipes.

Phase 11.2 desktop integration layer wrapping the existing Owlog Python core:
- Content-Length framed UTF-8 JSON-RPC 2.0 over stdin/stdout pipes only.
- Zero listening network ports, zero telemetry, zero background daemons.
- Strictly read-only, offline-only method allowlist with typed validation.
- Stdout contamination guard: engine stdout is redirected to stderr during dispatch.
- Sanitized error responses with credential redaction and no raw tracebacks.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Callable

MIN_PYTHON = (3, 12)

if sys.version_info < MIN_PYTHON:
    found = "{0}.{1}.{2}".format(*sys.version_info[:3])
    sys.stderr.write(
        "owlog.rpc requires Python 3.12 or newer (found Python " + found + ").\n"
    )
    raise SystemExit(2)

from owlog import __version__, checkpoint, resume, stub as instruction, unified
from owlog.agents import format_status as format_agents_status
from owlog.audit import append as audit_append, confirmed_ids
from owlog.errors import Exit, OwlogError
from owlog.identity import (
    find_duplicates,
    git_origin,
    init_project,
    list_registrations,
    load_bound_project,
    load_registration,
    path_project_id,
    pointer_home_notice,
    read_pointer_details,
    resolve_home_for_project,
)
from owlog.index import assert_fts5, rebuild as rebuild_index
from owlog.lock import exclusive
from owlog.markdown import TYPES as MEMORY_TYPES, content_hash, validate_new
from owlog.paths import (
    checkpoint_dir,
    global_memory,
    pointer_dir,
    pointer_file,
    project_db,
    project_memory,
    registration_file,
)
from owlog.platform_compat import (
    canonical_project_path,
    is_link_or_reparse,
    same_canonical_path,
    validate_absolute_root_path,
)
from owlog.search import recall as run_recall
from owlog.security import (
    MAX_BODY_CHARS,
    MAX_QUERY_CHARS,
    MAX_TITLE_CHARS,
    RECORD_ID_RE,
    SECRET_MESSAGE,
    looks_like_credential,
    open_verified_read,
    refuse_overlapping_home,
    refuse_symlinks_under_home,
    require_project_id,
    require_record_id,
    resolve_directory,
    resolve_home,
    safe_child,
    verify_memory_path,
)
from owlog.status import render as render_status
from owlog.store import ensure_home, read_memory, remember as store_remember

PROTOCOL_VERSION = "1.0"
SUPPORTED_PROTOCOLS: tuple[str, ...] = ("1.0",)

MAX_HEADER_BYTES = 4096
MAX_HEADER_LINES = 16
MAX_REQUEST_BYTES = 1_048_576  # 1 MiB strict incoming request frame cap
MAX_RESPONSE_BYTES = 4_194_304  # 4 MiB outgoing response frame cap
MAX_JSON_DEPTH = 16
MAX_ID_CHARS = 128
MIN_INT_ID = -(2**63)
MAX_INT_ID = 2**63 - 1
MAX_PATH_CHARS = 4096
MAX_CLIENT_FIELD_CHARS = 128
_ALLOWED_HEADERS = frozenset({"content-length", "content-type"})

# Standard JSON-RPC 2.0 error codes
ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603

# Owlog server error codes (-32000 to -32099)
ERR_UNSUPPORTED_PROTOCOL = -32001
ERR_FRAME_TOO_LARGE = -32002
ERR_USAGE = -32011
ERR_STUB = -32012
ERR_SECRET = -32013
ERR_PATH = -32014
ERR_UNREGISTERED = -32015
ERR_INDEX = -32016
ERR_STALE_PREVIEW = -32017

_EXIT_CODE_MAP: dict[int, tuple[int, str]] = {
    Exit.USAGE: (ERR_USAGE, "usage"),
    Exit.STUB: (ERR_STUB, "stub"),
    Exit.PATH: (ERR_PATH, "path"),
    Exit.UNREGISTERED: (ERR_UNREGISTERED, "unregistered"),
    Exit.INDEX: (ERR_INDEX, "index"),
}
_EXIT_CODE_MAP[Exit.SECRET] = (ERR_SECRET, "secret")

_PEM_PREFIX = "-" * 5 + "BEGIN "
_PEM_END = "-" * 5 + "END "
_REDACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(re.escape(_PEM_PREFIX) + r"[A-Z0-9 ]+-----[\s\S]*?" + re.escape(_PEM_END) + r"[A-Z0-9 ]+-----"),
    re.compile(re.escape(_PEM_PREFIX) + r"[A-Z0-9 ]+-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]+"),
    re.compile(r"xox[bpas]-[A-Za-z0-9-]+"),
    re.compile(r"(?i)(api[_-]?key|secret|password|token)(\s*[:=]\s*)\S+"),
)

_ALLOWED_METHODS: tuple[str, ...] = (
    "system.initialize",
    "system.version",
    "system.capabilities",
    "system.health",
    "system.shutdown",
    "projects.list",
    "project.status",
    "project.enroll.preview",
    "agents.status",
    "agents.integration.preview",
    "hooks.manage.preview",
    "memory.list",
    "memory.recall",
    "memory.save.preview",
    "checkpoint.list",
    "checkpoint.latest",
    "checkpoint.get",
    "checkpoint.resume",
    "checkpoint.save.preview",
    "discover.offline",
    "discover.online.preview",
    "mcp.status",
    "mcp.inspect.preview",
    "repos.inspect.preview",
    "skills.list",
    "skills.verify",
    "skills.quarantine.preview",
    "skills.inspect",
    "skills.manage.preview",
)

_WRITE_METHODS: tuple[str, ...] = (
    "project.enroll.apply",
    "memory.save.apply",
    "checkpoint.save.apply",
    "agents.integration.apply",
    "hooks.manage.apply",
    "skills.install.apply",
    "skills.manage.apply",
)

_ONLINE_METHODS: tuple[str, ...] = (
    "discover.online.execute",
    "mcp.inspect.execute",
    "repos.inspect.execute",
    "skills.quarantine.execute",
)

_SUPPORTED_INTEGRATION_AGENTS: tuple[str, ...] = (
    "antigravity",
    "gemini",
    "codex",
    "codex-desktop",
    "claude",
    "grok",
)
_HOOK_SUPPORTED_AGENTS: tuple[str, ...] = ("codex", "claude", "grok", "antigravity")
_INTEGRATION_OPERATIONS = frozenset({"connect", "repair", "disconnect", "rollback"})
_HOOK_OPERATIONS = frozenset({"enable", "disable"})
_FRIENDLY_HOST_NAMES: dict[str, str] = {
    "antigravity": "Google Antigravity",
    "gemini": "Gemini CLI",
    "codex": "Codex CLI",
    "codex-desktop": "Codex Desktop",
    "claude": "Claude Code",
    "grok": "Grok Build",
}
_LIVE_VERIFIED_NOTES: dict[str, str] = {
    "antigravity": "Antigravity CLI is live-verified on macOS only (IDE extensions and Windows remain pending).",
    "gemini": "Automatic hooks are disabled; Gemini CLI live verification is pending. Use manual resume.",
    "codex-desktop": "Manual handoff only; automatic lifecycle hooks are not supported.",
}

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")

_RPC_TOP_KEYS = frozenset({"jsonrpc", "id", "method", "params"})


class _FrameError(Exception):
    def __init__(self, code: int, message: str, *, fatal: bool = True) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fatal = fatal


class _RpcError(Exception):
    def __init__(self, code: int, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = sanitize_error_text(message)
        self.data = data


def sanitize_error_text(text: str) -> str:
    """Redact credential-like substrings and bound error message length."""
    cleaned = text.replace("\r", " ").replace("\n", " ").strip()
    for pattern in _REDACT_PATTERNS:
        if pattern.groups >= 2:
            cleaned = pattern.sub(r"\1\2[REDACTED]", cleaned)
        else:
            cleaned = pattern.sub("[REDACTED]", cleaned)
    if looks_like_credential(cleaned):
        return SECRET_MESSAGE
    if len(cleaned) > 500:
        cleaned = cleaned[:497] + "..."
    return cleaned or "Request failed."


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode a JSON-RPC message with Content-Length framing."""
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_RESPONSE_BYTES:
        fallback = {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {
                "code": ERR_INTERNAL,
                "message": "Response exceeds maximum allowed frame size.",
                "data": {"category": "response_limit"},
            },
        }
        body = json.dumps(fallback, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


def read_frame(stream: BinaryIO, *, max_bytes: int = MAX_REQUEST_BYTES) -> bytes | None:
    """Read one Content-Length framed payload from a binary stream.

    Returns ``None`` on clean EOF before any header bytes are read.
    Raises ``_FrameError`` on malformed headers, oversized frames, or truncated bodies.
    """
    headers: dict[str, str] = {}
    header_bytes = 0
    header_lines = 0

    while True:
        raw_line = stream.readline(MAX_HEADER_BYTES - header_bytes + 1)
        if not raw_line:
            if header_lines == 0:
                return None
            raise _FrameError(ERR_PARSE, "Unexpected EOF while reading frame headers.", fatal=True)
        header_bytes += len(raw_line)
        if header_bytes > MAX_HEADER_BYTES:
            raise _FrameError(ERR_INVALID_REQUEST, "Frame headers exceed maximum byte limit.", fatal=True)
        if raw_line in (b"\r\n", b"\n"):
            break
        if not raw_line.endswith(b"\n"):
            raise _FrameError(ERR_INVALID_REQUEST, "Header line exceeds maximum byte limit.", fatal=True)
        header_lines += 1
        if header_lines > MAX_HEADER_LINES:
            raise _FrameError(ERR_INVALID_REQUEST, "Too many frame headers.", fatal=True)
        try:
            line = raw_line.decode("ascii").rstrip("\r\n")
        except UnicodeDecodeError as exc:
            raise _FrameError(ERR_INVALID_REQUEST, "Frame headers must be ASCII.", fatal=True) from exc
        if ":" not in line:
            raise _FrameError(ERR_INVALID_REQUEST, "Malformed frame header line.", fatal=True)
        name, value = line.split(":", 1)
        key = name.strip().lower()
        val = value.strip()
        if not key:
            raise _FrameError(ERR_INVALID_REQUEST, "Empty frame header name.", fatal=True)
        if key not in _ALLOWED_HEADERS:
            raise _FrameError(ERR_INVALID_REQUEST, f"Unsupported frame header: {key}.", fatal=True)
        if key in headers:
            raise _FrameError(ERR_INVALID_REQUEST, f"Duplicate frame header: {key}.", fatal=True)
        headers[key] = val

    raw_len = headers.get("content-length")
    if raw_len is None or not (raw_len.isascii() and raw_len.isdigit()):
        raise _FrameError(ERR_INVALID_REQUEST, "Missing or invalid Content-Length header.", fatal=True)
    length = int(raw_len)
    if length <= 0:
        raise _FrameError(ERR_INVALID_REQUEST, "Content-Length must be positive.", fatal=True)
    if length > max_bytes:
        raise _FrameError(
            ERR_FRAME_TOO_LARGE,
            f"Frame size {length} exceeds limit of {max_bytes} bytes.",
            fatal=True,
        )

    content_type = headers.get("content-type")
    if content_type is not None:
        folded_ct = content_type.lower()
        if "json" not in folded_ct:
            raise _FrameError(ERR_INVALID_REQUEST, "Unsupported Content-Type header.", fatal=True)

    chunks = bytearray()
    remaining = length
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            raise _FrameError(ERR_PARSE, "Unexpected EOF while reading frame body.", fatal=True)
        chunks.extend(chunk)
        remaining -= len(chunk)
    return bytes(chunks)


def _check_json_depth(value: Any, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise _RpcError(ERR_INVALID_REQUEST, "JSON payload exceeds maximum nesting depth.")
    if isinstance(value, dict):
        for item in value.values():
            _check_json_depth(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_json_depth(item, depth + 1)


def _reject_nan_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant: {token}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise _RpcError(ERR_INVALID_REQUEST, "Duplicate JSON object key.")
        obj[key] = value
    return obj


def parse_json_payload(raw_bytes: bytes) -> Any:
    """Decode strict UTF-8 and parse bounded standard JSON without duplicate keys."""
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise _RpcError(ERR_PARSE, "Payload must be valid UTF-8.") from exc
    try:
        parsed = json.loads(
            text,
            parse_constant=_reject_nan_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except _RpcError:
        raise
    except (ValueError, RecursionError) as exc:
        raise _RpcError(ERR_PARSE, "Malformed JSON payload.") from exc
    _check_json_depth(parsed)
    return parsed


def _validate_request_id(raw_id: Any) -> int | str | None:
    if raw_id is None:
        return None
    if isinstance(raw_id, bool):
        raise _RpcError(ERR_INVALID_REQUEST, "Request id must be an integer, string, or null.")
    if isinstance(raw_id, int):
        if raw_id < MIN_INT_ID or raw_id > MAX_INT_ID:
            raise _RpcError(ERR_INVALID_REQUEST, "Request id integer is out of bounds.")
        return raw_id
    if isinstance(raw_id, str):
        if len(raw_id) > MAX_ID_CHARS or "\x00" in raw_id:
            raise _RpcError(ERR_INVALID_REQUEST, "Invalid request id string.")
        return raw_id
    raise _RpcError(ERR_INVALID_REQUEST, "Request id must be an integer, string, or null.")


def _check_allowed_params(params: dict[str, Any], allowed: frozenset[str]) -> None:
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise _RpcError(
            ERR_INVALID_PARAMS,
            f"Unknown parameter(s): {', '.join(unknown[:8])}.",
        )


def _opt_str(
    params: dict[str, Any],
    key: str,
    *,
    max_len: int = MAX_PATH_CHARS,
    allow_empty: bool = False,
) -> str | None:
    if key not in params or params[key] is None:
        return None
    value = params[key]
    if not isinstance(value, str):
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must be a string.")
    if "\x00" in value:
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must not contain null bytes.")
    if not allow_empty and not value.strip():
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must not be empty.")
    if len(value) > max_len:
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' exceeds maximum length ({max_len}).")
    return value


def _req_str(
    params: dict[str, Any],
    key: str,
    *,
    max_len: int = MAX_PATH_CHARS,
) -> str:
    value = _opt_str(params, key, max_len=max_len, allow_empty=False)
    if value is None:
        raise _RpcError(ERR_INVALID_PARAMS, f"Missing required parameter '{key}'.")
    return value


def _opt_bool(params: dict[str, Any], key: str, default: bool = False) -> bool:
    if key not in params or params[key] is None:
        return default
    value = params[key]
    if not isinstance(value, bool):
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must be a boolean.")
    return value


def _opt_int(
    params: dict[str, Any],
    key: str,
    *,
    default: int | None,
    minimum: int,
    maximum: int,
) -> int | None:
    if key not in params or params[key] is None:
        return default
    value = params[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must be an integer.")
    if value < minimum or value > maximum:
        raise _RpcError(
            ERR_INVALID_PARAMS,
            f"Parameter '{key}' must be between {minimum} and {maximum}.",
        )
    return value


def _validate_absolute_rpc_path(raw_path: str, label: str) -> Path:
    path = Path(raw_path)
    if not path.is_absolute():
        raise OwlogError(Exit.PATH, f"Parameter '{label}' must be an absolute path.")
    if ".." in path.parts:
        raise OwlogError(Exit.PATH, f"Parameter '{label}' must not contain parent traversal segments.")
    return path


def _resolve_project_dir(raw_path: str | None) -> Path | None:
    if raw_path is None:
        return None
    raw = _validate_absolute_rpc_path(raw_path, "project_path")
    resolved, requested_symlink = resolve_directory(raw)
    if requested_symlink or is_link_or_reparse(raw):
        raise OwlogError(Exit.PATH, "Refusing a symlinked project directory.")
    return resolved


def _resolve_read_home(home_param: str | None, project: Path | None) -> tuple[Path, str]:
    if home_param is not None:
        _validate_absolute_rpc_path(home_param, "home")
    if project is not None:
        home, source = resolve_home_for_project(home_param, project)
        refuse_overlapping_home(project, home)
        return home, source
    if home_param is not None:
        return resolve_home(home_param), "param"
    return resolve_home(None), "env" if os.environ.get("OWLOG_HOME") else "default"


def _parse_key_value_lines(text: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Parse structured key: value lines and agent lines from read-only text outputs."""
    fields: dict[str, Any] = {}
    agents: list[dict[str, str]] = []
    for line in text.splitlines():
        if line.startswith("agent "):
            parts = line.split()
            if len(parts) >= 2:
                entry: dict[str, str] = {"id": parts[1]}
                for token in parts[2:]:
                    if "=" in token:
                        k, v = token.split("=", 1)
                        entry[k] = v
                agents.append(entry)
            continue
        if ": " in line:
            key, val = line.split(": ", 1)
            if key in fields:
                existing = fields[key]
                if isinstance(existing, list):
                    existing.append(val)
                else:
                    fields[key] = [existing, val]
            else:
                fields[key] = val
    return fields, agents


class RpcServer:
    """Stateful JSON-RPC 2.0 dispatcher for one stdio session.

    Defaults to strictly read-only mode (``allow_writes=False``). When launched
    by the desktop Rust supervisor with ``allow_writes=True``, only explicitly
    allowlisted two-phase write methods with preview-digest revalidation are enabled.
    """

    def __init__(
        self,
        *,
        allow_writes: bool = False,
        allow_online: bool = False,
        online_transport: Any = None,
    ) -> None:
        self.allow_writes = bool(allow_writes)
        self.allow_online = bool(allow_online)
        self._online_transport = online_transport
        self.initialized = False
        self.negotiated_protocol = PROTOCOL_VERSION
        self.client_info: dict[str, str] | None = None
        self.shutdown_requested = False
        self._handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "system.initialize": self._system_initialize,
            "system.version": self._system_version,
            "system.capabilities": self._system_capabilities,
            "system.health": self._system_health,
            "system.shutdown": self._system_shutdown,
            "projects.list": self._projects_list,
            "project.status": self._project_status,
            "project.enroll.preview": self._project_enroll_preview,
            "agents.status": self._agents_status,
            "agents.integration.preview": self._agents_integration_preview,
            "hooks.manage.preview": self._hooks_manage_preview,
            "memory.list": self._memory_list,
            "memory.recall": self._memory_recall,
            "memory.save.preview": self._memory_save_preview,
            "checkpoint.list": self._checkpoint_list,
            "checkpoint.latest": self._checkpoint_latest,
            "checkpoint.get": self._checkpoint_get,
            "checkpoint.resume": self._checkpoint_resume,
            "checkpoint.save.preview": self._checkpoint_save_preview,
            "discover.offline": self._discover_offline,
            "discover.online.preview": self._discover_online_preview,
            "mcp.status": self._mcp_status,
            "mcp.inspect.preview": self._mcp_inspect_preview,
            "repos.inspect.preview": self._repos_inspect_preview,
            "skills.list": self._skills_list,
            "skills.verify": self._skills_verify,
            "skills.quarantine.preview": self._skills_quarantine_preview,
            "skills.inspect": self._skills_inspect,
            "skills.manage.preview": self._skills_manage_preview,
        }
        if self.allow_writes:
            self._handlers["project.enroll.apply"] = self._project_enroll_apply
            self._handlers["memory.save.apply"] = self._memory_save_apply
            self._handlers["checkpoint.save.apply"] = self._checkpoint_save_apply
            self._handlers["agents.integration.apply"] = self._agents_integration_apply
            self._handlers["hooks.manage.apply"] = self._hooks_manage_apply
            self._handlers["skills.install.apply"] = self._skills_install_apply
            self._handlers["skills.manage.apply"] = self._skills_manage_apply
        if self.allow_online:
            self._handlers["discover.online.execute"] = self._discover_online_execute
            self._handlers["mcp.inspect.execute"] = self._mcp_inspect_execute
            self._handlers["repos.inspect.execute"] = self._repos_inspect_execute
            if self.allow_writes:
                self._handlers["skills.quarantine.execute"] = self._skills_quarantine_execute

    def _active_methods(self) -> list[str]:
        methods = list(_ALLOWED_METHODS)
        if self.allow_writes:
            methods.extend(_WRITE_METHODS)
        if self.allow_online:
            for name in _ONLINE_METHODS:
                if name == "skills.quarantine.execute" and not self.allow_writes:
                    continue
                methods.append(name)
        return methods

    def _mode_label(self) -> str:
        return "approved-writes" if self.allow_writes else "read-only"

    def handle_message(self, raw_bytes: bytes) -> dict[str, Any] | None:
        """Parse and dispatch one JSON-RPC request frame.

        Returns ``None`` for valid notifications that omit ``id``.
        """
        req_id: int | str | None = None
        has_id = False
        try:
            payload = parse_json_payload(raw_bytes)
            if not isinstance(payload, dict):
                raise _RpcError(ERR_INVALID_REQUEST, "JSON-RPC payload must be an object.")
            unknown_top = sorted(set(payload) - _RPC_TOP_KEYS)
            if unknown_top:
                raise _RpcError(
                    ERR_INVALID_REQUEST,
                    f"Unknown top-level field(s): {', '.join(unknown_top[:8])}.",
                )
            if payload.get("jsonrpc") != "2.0":
                raise _RpcError(ERR_INVALID_REQUEST, "Field 'jsonrpc' must be '2.0'.")
            if "id" in payload:
                has_id = True
                req_id = _validate_request_id(payload["id"])
            method = payload.get("method")
            if not isinstance(method, str) or not method or len(method) > 128 or "\x00" in method:
                raise _RpcError(ERR_INVALID_REQUEST, "Field 'method' must be a non-empty string.")
            raw_params = payload.get("params", {})
            if not isinstance(raw_params, dict):
                raise _RpcError(ERR_INVALID_PARAMS, "Field 'params' must be a JSON object.")

            handler = self._handlers.get(method)
            if handler is None:
                raise _RpcError(ERR_METHOD_NOT_FOUND, f"Method not allowed or unknown: {method}.")
            if not has_id and method != "system.shutdown":
                raise _RpcError(ERR_INVALID_REQUEST, "Unexpected notification: request id is required.")

            # Isolate engine stdout and sanitize stderr so stray output never contaminates framing or leaks secrets.
            out_sink = io.StringIO()
            err_sink = io.StringIO()
            with contextlib.redirect_stdout(out_sink), contextlib.redirect_stderr(err_sink):
                result = handler(raw_params)
            stray_out = out_sink.getvalue()
            if stray_out:
                sys.stderr.write(f"[owlog.rpc] redirected stray stdout ({len(stray_out)} chars)\n")
            stray_err = err_sink.getvalue().strip()
            if stray_err:
                sys.stderr.write(f"[owlog.rpc] {sanitize_error_text(stray_err)}\n")

            if not has_id:
                return None
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except _RpcError as exc:
            return self._error_response(req_id if has_id else None, exc.code, exc.message, exc.data)
        except OwlogError as exc:
            code, category = _EXIT_CODE_MAP.get(exc.code, (ERR_INTERNAL, "engine"))
            return self._error_response(
                req_id if has_id else None,
                code,
                sanitize_error_text(exc.message),
                {"owlog_exit": exc.code, "category": category},
            )
        except Exception:
            # Never leak raw stack traces or unverified exception text over RPC.
            return self._error_response(
                req_id if has_id else None,
                ERR_INTERNAL,
                "Internal engine error.",
                {"category": "internal"},
            )

    @staticmethod
    def _error_response(
        req_id: int | str | None,
        code: int,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        error: dict[str, Any] = {"code": code, "message": sanitize_error_text(message)}
        if data is not None:
            error["data"] = data
        return {"jsonrpc": "2.0", "id": req_id, "error": error}

    # --- Read-only allowlisted method handlers ---

    def _system_initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.initialized:
            raise _RpcError(ERR_INVALID_REQUEST, "Session is already initialized.")
        _check_allowed_params(
            params,
            frozenset({"protocol_version", "client_name", "client_version"}),
        )
        requested = _req_str(params, "protocol_version", max_len=32)
        if requested not in SUPPORTED_PROTOCOLS:
            raise _RpcError(
                ERR_UNSUPPORTED_PROTOCOL,
                f"Unsupported protocol version '{requested}'.",
                {"supported_protocols": list(SUPPORTED_PROTOCOLS)},
            )
        client_name = _opt_str(params, "client_name", max_len=MAX_CLIENT_FIELD_CHARS)
        client_version = _opt_str(params, "client_version", max_len=MAX_CLIENT_FIELD_CHARS)
        self.initialized = True
        self.negotiated_protocol = requested
        if client_name or client_version:
            self.client_info = {
                "name": client_name or "unknown",
                "version": client_version or "unknown",
            }
        return {
            "protocol_version": self.negotiated_protocol,
            "supported_protocols": list(SUPPORTED_PROTOCOLS),
            "engine_version": __version__,
            "mode": self._mode_label(),
            "methods": self._active_methods(),
        }

    def _system_version(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset())
        return {
            "engine_version": __version__,
            "protocol_version": self.negotiated_protocol,
            "supported_protocols": list(SUPPORTED_PROTOCOLS),
            "python_version": "{0}.{1}.{2}".format(*sys.version_info[:3]),
            "sqlite_version": sqlite3.sqlite_version,
            "platform": sys.platform,
            "mode": self._mode_label(),
        }

    def _system_capabilities(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset())
        return {
            "protocol_version": self.negotiated_protocol,
            "supported_protocols": list(SUPPORTED_PROTOCOLS),
            "transport": "stdio-content-length-jsonrpc-2.0",
            "max_request_bytes": MAX_REQUEST_BYTES,
            "max_response_bytes": MAX_RESPONSE_BYTES,
            "methods": self._active_methods(),
            "mode": self._mode_label(),
            "offline_only": not self.allow_online,
            "writes": self.allow_writes,
            "online_discovery": self.allow_online,
            "skill_install": self.allow_writes,
            "agent_config_writes": False,
            "listening_network_ports": False,
            "telemetry": False,
        }

    def _system_health(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"home"}))
        home_param = _opt_str(params, "home")
        home, home_source = _resolve_read_home(home_param, None)
        connection = sqlite3.connect(":memory:")
        try:
            assert_fts5(connection)
        finally:
            connection.close()
        return {
            "status": "ok",
            "fts5": True,
            "fts5vocab": True,
            "sqlite_version": sqlite3.sqlite_version,
            "python_version": "{0}.{1}.{2}".format(*sys.version_info[:3]),
            "home": str(home),
            "home_source": home_source,
            "home_exists": home.exists(),
            "mode": "read-only",
            "writes": False,
        }

    def _system_shutdown(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset())
        self.shutdown_requested = True
        return {"status": "shutting_down"}

    def _projects_list(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"home"}))
        home, home_source = _resolve_read_home(_opt_str(params, "home"), None)
        if not home.exists():
            return {
                "home": str(home),
                "home_source": home_source,
                "home_exists": False,
                "projects": [],
                "writes": False,
            }
        audited = confirmed_ids(home)
        items: list[dict[str, Any]] = []
        for reg in list_registrations(home):
            primary_str = reg.paths[0] if reg.paths else ""
            primary = Path(primary_str) if primary_str else None
            exists = bool(primary and primary.is_dir() and not is_link_or_reparse(primary))
            name = primary.name if primary and primary.name else reg.project_id
            scan = read_memory(project_memory(home, reg.project_id), "project", audited, home=home)

            cp_status = "absent"
            cp_phase = ""
            cp_task = ""
            cp_updated = ""
            agents_md = "not rendered"
            claude_md = "not rendered"
            gemini_md = "not rendered"
            integration = "not-applied"
            if exists and primary is not None:
                try:
                    latest_cp = checkpoint.latest(home, primary)
                    cp_status = str(latest_cp.get("status", "absent"))
                    if cp_status in {"current", "stale"}:
                        cp_phase = str(latest_cp.get("phase", ""))
                        cp_task = str(latest_cp.get("current_task", ""))
                        cp_updated = str(latest_cp.get("created_at", ""))
                except OwlogError:
                    cp_status = "unavailable"
                try:
                    agents_md = instruction.inspect(primary / "AGENTS.md")
                    claude_md = instruction.inspect(primary / "CLAUDE.md")
                    gemini_md = instruction.inspect(primary / "GEMINI.md")
                    states = (agents_md, claude_md, gemini_md)
                    if any(
                        s in {"conflict", "over-budget", "symlink", "missing markers"}
                        or (s.isdigit() and int(s) > 1600)
                        for s in states
                    ):
                        integration = "attention"
                    elif any(s.isdigit() and int(s) <= 1600 for s in states):
                        integration = "applied"
                    else:
                        integration = "not-applied"
                except OwlogError:
                    integration = "unavailable"

            items.append(
                {
                    "project_id": reg.project_id,
                    "name": name,
                    "primary_path": primary_str,
                    "paths": list(reg.paths),
                    "origin": reg.origin,
                    "created": reg.created,
                    "exists": exists,
                    "confirmed_memories": len(scan.active),
                    "observed_memories": len(scan.observed),
                    "checkpoint_status": cp_status,
                    "checkpoint_phase": cp_phase,
                    "checkpoint_task": cp_task,
                    "checkpoint_updated": cp_updated,
                    "agents_md": agents_md,
                    "claude_md": claude_md,
                    "gemini_md": gemini_md,
                    "integration": integration,
                }
            )
        items.sort(
            key=lambda p: (
                bool(p["exists"]),
                (p["confirmed_memories"] + p["observed_memories"]) > 0,
                p["checkpoint_updated"] or "",
                p["created"] or "",
                p["name"].casefold(),
            ),
            reverse=True,
        )
        return {
            "home": str(home),
            "home_source": home_source,
            "home_exists": True,
            "projects": items,
            "writes": False,
        }

    def _project_status(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "home"}))
        project = _resolve_project_dir(_opt_str(params, "project_path"))
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        text, exit_code, stats = render_status(
            home,
            project,
            rebuild_index=False,
            home_source=home_source,
        )
        fields, _ = _parse_key_value_lines(text)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project) if project is not None else None,
            "exit_code": exit_code,
            "fields": fields,
            "stats": stats,
            "text": text,
            "writes": False,
        }

    def _inspect_enrollment_state(
        self,
        raw_project: str,
        home_param: str | None,
        share_with: str | None,
    ) -> tuple[Path, Path, str, dict[str, Any]]:
        """Read-only inspection for two-phase project enrollment. Never writes to disk."""
        err_msg = validate_absolute_root_path(raw_project)
        if err_msg is not None:
            raise OwlogError(Exit.PATH, err_msg)
        project = _resolve_project_dir(raw_project)
        assert project is not None
        if project == Path(project.anchor):
            raise OwlogError(Exit.PATH, "Refusing to enroll the filesystem root directory.")
        if not os.access(project, os.R_OK):
            raise OwlogError(Exit.PATH, "Selected folder is not readable.")

        home, home_source = _resolve_read_home(home_param, project)
        if share_with is not None:
            require_project_id(share_with)

        pdir = pointer_dir(project)
        pfile = pointer_file(project)
        if is_link_or_reparse(pdir) or is_link_or_reparse(pfile):
            raise OwlogError(Exit.PATH, "Refusing a symlinked .owlog binding inside the selected folder.")
        if pdir.exists() and not pdir.is_dir():
            raise OwlogError(Exit.PATH, "Cannot enroll: '.owlog' exists and is not a directory.")

        pointer_details = read_pointer_details(project)
        pointer_sha = (
            hashlib.sha256(pfile.read_bytes()).hexdigest()
            if pfile.is_file()
            else "absent"
        )
        pointer_notice = pointer_home_notice(home, project)

        canonical = canonical_project_path(project)
        computed_id = path_project_id(project)
        origin = git_origin(project)
        is_git_repo = (project / ".git").exists() or origin is not None
        home_exists = home.exists()

        existing_reg = None
        if home_exists:
            existing_reg = load_bound_project(home, project)

        # Also inspect if computed_id or pointer_id already has a registration in home.
        pointer_id = pointer_details[0] if pointer_details is not None else None
        pointer_custom_home = pointer_details[1] if pointer_details is not None else None

        target_id = share_with or pointer_id or computed_id
        target_reg_path = registration_file(home, target_id)
        target_reg_sha = (
            hashlib.sha256(target_reg_path.read_bytes()).hexdigest()
            if target_reg_path.is_file() and not is_link_or_reparse(target_reg_path)
            else "absent"
        )

        duplicates_list: list[dict[str, Any]] = []
        if home_exists and origin is not None:
            for dup in find_duplicates(home, origin, existing_reg.project_id if existing_reg else target_id):
                first_path = dup.paths[0] if dup.paths else ""
                duplicates_list.append(
                    {
                        "project_id": dup.project_id,
                        "name": Path(first_path).name if first_path else dup.project_id,
                        "paths": list(dup.paths),
                        "origin": dup.origin,
                    }
                )
        duplicates_list.sort(key=lambda item: item["project_id"])

        share_target_reg = None
        if share_with is not None:
            if not home_exists or not registration_file(home, share_with).is_file():
                raise OwlogError(Exit.PATH, f"No existing project found with id '{share_with}'.")
            share_target_reg = load_registration(home, share_with)

        # Classify exact enrollment state safely without ever silently overwriting bindings.
        status = "new"
        recommended_action = "initialize"
        can_apply = True
        blocking_reason = ""
        requires_share_confirmation = False
        existing_project_id: str | None = None
        planned_creates: list[str] = []

        if pointer_details is not None and pointer_custom_home is not None and home_source == "project-pointer":
            # Existing custom memory home is verified and bound!
            status = "custom_home_bound"
            recommended_action = "reconnect"
            existing_project_id = pointer_id
        elif pointer_details is not None and pointer_custom_home is not None and home_param is None and home_source != "project-pointer":
            # Pointer references a custom memory home that is missing or unverified.
            status = "custom_home_unavailable"
            recommended_action = "blocked"
            can_apply = False
            existing_project_id = pointer_id
            blocking_reason = (
                pointer_notice
                or "This folder is already linked to a custom memory folder that is currently unavailable."
            )
        elif existing_reg is not None:
            status = "already_enrolled"
            recommended_action = "reconnect"
            existing_project_id = existing_reg.project_id
        elif pointer_id is not None:
            # Folder has an existing .owlog/project.json but this path isn't bound in `home`.
            existing_project_id = pointer_id
            if home_exists and registration_file(home, pointer_id).is_file():
                if share_with == pointer_id:
                    status = "pointer_unregistered"
                    recommended_action = "share"
                    planned_creates = [
                        f"Add folder path alias to existing project {pointer_id}",
                        ".owlog/project.json (verified)",
                    ]
                else:
                    status = "pointer_unregistered"
                    recommended_action = "confirm_alias"
                    can_apply = False
                    requires_share_confirmation = True
                    blocking_reason = (
                        "This folder already points to an existing OwlogBrain project. "
                        "Confirm sharing to attach this folder path without overwriting memory."
                    )
            else:
                status = "pointer_orphaned"
                recommended_action = "blocked"
                can_apply = False
                blocking_reason = (
                    "This folder already has an OwlogBrain binding that does not exist in the active memory folder. "
                    "Existing bindings are never overwritten automatically."
                )
        elif share_with is not None and share_target_reg is not None:
            status = "share_requested"
            recommended_action = "share"
            existing_project_id = share_with
            if not pfile.exists():
                planned_creates.append(".owlog/project.json")
            planned_creates.append(f"Attach folder alias to existing project {share_with}")
        else:
            # Check for path-id collision in active home (same computed_id, different path).
            if home_exists and registration_file(home, computed_id).is_file():
                existing_by_id = load_registration(home, computed_id)
                if any(same_canonical_path(p, canonical) for p in existing_by_id.paths):
                    status = "already_enrolled"
                    recommended_action = "reconnect"
                    existing_project_id = existing_by_id.project_id
                else:
                    status = "id_collision"
                    recommended_action = "blocked"
                    can_apply = False
                    existing_project_id = existing_by_id.project_id
                    blocking_reason = "Another folder already uses this project identity. Refusing to overwrite."
            else:
                if duplicates_list:
                    status = "duplicate_origin"
                    recommended_action = "initialize_separate"
                else:
                    status = "new"
                    recommended_action = "initialize"
                if not home_exists:
                    planned_creates.append("Local OwlogBrain memory folder (owlog.json)")
                if not pfile.exists():
                    planned_creates.append(".owlog/project.json")
                planned_creates.append(f"Project metadata (projects/{computed_id}/project.json)")
                planned_creates.append(f"Search index cache (projects/{computed_id}/index.sqlite)")

        # Check folder writability before allowing creation of .owlog/project.json.
        if can_apply and recommended_action != "reconnect" and not pfile.exists():
            check_target = pdir if pdir.exists() else project
            if not os.access(check_target, os.W_OK):
                can_apply = False
                recommended_action = "blocked"
                blocking_reason = "OwlogBrain does not have permission to create .owlog inside this folder."

        effective_project_id = existing_project_id or target_id
        digest_input = {
            "canonical_path": canonical,
            "home": str(home),
            "home_exists": home_exists,
            "home_source": home_source,
            "share_with": share_with or "",
            "status": status,
            "recommended_action": recommended_action,
            "project_id": effective_project_id,
            "is_git_repo": is_git_repo,
            "origin": origin or "",
            "pdir_exists": pdir.exists(),
            "pointer_sha": pointer_sha,
            "target_reg_sha": target_reg_sha,
            "duplicates": [(d["project_id"], d["paths"]) for d in duplicates_list],
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload: dict[str, Any] = {
            "project_path": canonical,
            "folder_name": project.name or canonical,
            "project_id": effective_project_id,
            "home": str(home),
            "home_source": home_source,
            "home_exists": home_exists,
            "custom_home": pointer_custom_home if status == "custom_home_bound" else None,
            "is_git_repo": is_git_repo,
            "origin": origin,
            "status": status,
            "recommended_action": recommended_action,
            "can_apply": can_apply,
            "blocking_reason": blocking_reason,
            "requires_share_confirmation": requires_share_confirmation,
            "existing_project_id": existing_project_id,
            "share_with": share_with,
            "duplicates": duplicates_list,
            "planned_creates": planned_creates,
            "will_modify_agents": False,
            "will_install_skills": False,
            "will_configure_mcp": False,
            "will_enable_hooks": False,
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, payload

    def _project_enroll_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "home", "share_with"}))
        raw_project = _req_str(params, "project_path")
        home_param = _opt_str(params, "home")
        share_with = _opt_str(params, "share_with", max_len=64)
        _project, _home, _source, payload = self._inspect_enrollment_state(
            raw_project,
            home_param,
            share_with,
        )
        return payload

    def _project_enroll_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "share_with", "expected_preview_digest"}),
        )
        raw_project = _req_str(params, "project_path")
        home_param = _opt_str(params, "home")
        share_with = _opt_str(params, "share_with", max_len=64)
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")

        project, home, home_source, preview = self._inspect_enrollment_state(
            raw_project,
            home_param,
            share_with,
        )
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "The selected folder or memory state changed since preview. Please review the updated preview.",
                {"category": "stale_preview"},
            )
        if not preview["can_apply"]:
            raise OwlogError(
                Exit.PATH,
                preview["blocking_reason"] or "This folder cannot be enrolled in its current state.",
            )

        if preview["recommended_action"] == "reconnect":
            return {
                "status": "reconnected",
                "project_id": preview["project_id"],
                "project_path": preview["project_path"],
                "folder_name": preview["folder_name"],
                "home": str(home),
                "home_source": home_source,
                "shared": False,
                "created_files": [],
                "writes": False,
            }

        ensure_home(home)
        with exclusive(home):
            # Re-verify pointer/registration/origin/duplicate state under the exclusive lock before writing.
            _, _, _, locked_preview = self._inspect_enrollment_state(raw_project, home_param, share_with)
            if (
                locked_preview["status"] != preview["status"]
                or locked_preview["project_id"] != preview["project_id"]
                or locked_preview["origin"] != preview["origin"]
                or locked_preview["duplicates"] != preview["duplicates"]
                or locked_preview["is_git_repo"] != preview["is_git_repo"]
                or locked_preview["can_apply"] != preview["can_apply"]
            ):
                raise _RpcError(
                    ERR_STALE_PREVIEW,
                    "The selected folder or memory state changed before enrollment could complete.",
                    {"category": "stale_preview"},
                )
            if preview["home_exists"] and locked_preview["preview_digest"] != expected_digest:
                raise _RpcError(
                    ERR_STALE_PREVIEW,
                    "The selected folder or memory state changed since preview. Please review the updated preview.",
                    {"category": "stale_preview"},
                )

            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            result = init_project(home, project, share_with=share_with, stamp=stamp)
            db = project_db(home, result.project_id)
            if not db.exists():
                rebuild_index(db, [], [], home=home)
            audit_append(
                home,
                command="desktop-project-enroll",
                project_id=result.project_id,
                record_id=None,
                title=project.name[:120] if project.name else None,
                paths=[".owlog/project.json"],
                exit_code=Exit.OK,
                actor="user",
            )
        return {
            "status": "shared" if result.shared else "enrolled",
            "project_id": result.project_id,
            "project_path": preview["project_path"],
            "folder_name": preview["folder_name"],
            "home": str(home),
            "home_source": home_source,
            "shared": result.shared,
            "created_files": list(preview["planned_creates"]),
            "writes": True,
        }

    @staticmethod
    def _extract_user_content(text: str) -> str:
        region = instruction._region(text)
        if region is None:
            return text.strip()
        start = text.find(instruction.START)
        end = text.find(instruction.END)
        kept = text[:start] + text[end + len(instruction.END) :]
        return kept.strip()

    @classmethod
    def _inspect_instruction_file(cls, project: Path, filename: str) -> dict[str, Any]:
        path = project / filename
        state = instruction.inspect(path)
        plan_action, _, _ = instruction.managed_plans(project, merge=False, names=(filename,))[0]
        status_map = {
            "unchanged": "up_to_date",
            "replace": "outdated",
            "create": "not_connected",
            "refuse-unmarked": "unmarked",
            "refuse-broken": "broken",
            "refuse-symlink": "symlink",
            "refuse-unreadable": "unreadable",
        }
        status = status_map.get(plan_action, "unreadable")
        needs_repair = status in {"outdated", "broken"} or (state.isdigit() and int(state) > 1600)
        has_user_content = False
        user_excerpt = ""
        if path.exists() and not is_link_or_reparse(path) and path.is_file():
            try:
                raw = path.read_bytes()
                if len(raw) <= 262_144:
                    user_text = cls._extract_user_content(raw.decode("utf-8"))
                    if user_text:
                        has_user_content = True
                        safe_excerpt = sanitize_error_text(user_text)
                        user_excerpt = safe_excerpt[:580] + ("..." if len(safe_excerpt) > 580 else "")
            except (OSError, UnicodeError):
                pass
        return {
            "filename": filename,
            "state": state,
            "status": status,
            "needs_repair": needs_repair,
            "has_user_content": has_user_content,
            "user_content_excerpt": user_excerpt,
            "backup_available": instruction.backup_status(path) == "available",
            "shared_readers": list(instruction.shared_readers(filename)),
        }

    @staticmethod
    def _inspect_hook_statuses(home: Path, project: Path) -> list[dict[str, Any]]:
        from owlog import hooks as hooks_mod

        project_id = path_project_id(project)
        results: list[dict[str, Any]] = []
        for agent in _SUPPORTED_INTEGRATION_AGENTS:
            if agent in _HOOK_SUPPORTED_AGENTS:
                rel_path = str(hooks_mod._FILES[agent])
                try:
                    rep = hooks_mod.manage(home, project, agent, "status", "")
                    status = str(rep.get("status", "unavailable"))
                    events = list(rep.get("events", []))
                    error = sanitize_error_text(str(rep.get("error", "")))
                except (OSError, OwlogError) as exc:
                    status = "unavailable"
                    events = []
                    error = sanitize_error_text(getattr(exc, "message", str(exc)))
                rollback_available = False
                try:
                    snap = hooks_mod._load_snapshot(home, project_id, agent)
                    target = hooks_mod._target(project, agent)
                    if snap is not None and target.is_file() and not is_link_or_reparse(target):
                        raw = target.read_bytes()
                        rollback_available = hooks_mod._sha(raw) == snap.get("written_sha256")
                    elif snap is None and target.is_file() and not is_link_or_reparse(target):
                        fresh = hooks_mod._document(project, agent)
                        rollback_available = target.read_bytes() == hooks_mod._encode(fresh)
                except (OSError, OwlogError):
                    rollback_available = False
                if rollback_available and status != "managed":
                    status = "conflict"
                    error = (
                        "Existing Owlog hook points to a previous or relocated launcher path. "
                        "Disable automatic handoff to roll back cleanly, then re-enable from this location."
                    )
                results.append(
                    {
                        "agent": agent,
                        "supported": True,
                        "mode": "automatic",
                        "status": status,
                        "path": rel_path,
                        "events": events,
                        "rollback_available": rollback_available,
                        "error": error,
                        "live_verified_note": _LIVE_VERIFIED_NOTES.get(agent, ""),
                    }
                )
            else:
                results.append(
                    {
                        "agent": agent,
                        "supported": False,
                        "mode": "manual",
                        "status": "manual",
                        "path": None,
                        "events": [],
                        "rollback_available": False,
                        "error": "",
                        "live_verified_note": _LIVE_VERIFIED_NOTES.get(agent, ""),
                    }
                )
        return results

    def _agents_status(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "home"}))
        project = _resolve_project_dir(_opt_str(params, "project_path"))
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        project_id: str | None = None
        if project is not None and home.exists():
            registration = load_bound_project(home, project)
            if registration is not None:
                project_id = registration.project_id
        text = format_agents_status(project, project_id, home=home)
        fields, agents = _parse_key_value_lines(text)
        instruction_files = (
            [self._inspect_instruction_file(project, name) for name in instruction.ALL_NAMES]
            if project is not None
            else []
        )
        hook_statuses = (
            self._inspect_hook_statuses(home, project)
            if project is not None and project_id is not None
            else []
        )
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project) if project is not None else None,
            "project_id": project_id,
            "agents": agents,
            "fields": fields,
            "instruction_files": instruction_files,
            "hook_statuses": hook_statuses,
            "launcher_state": instruction.launcher_state(),
            "text": text,
            "executed": False,
            "writes": False,
        }

    @staticmethod
    def _simulate_rollback_action(path: Path, backup: Path | None) -> str:
        if is_link_or_reparse(path):
            return "refuse-symlink"
        if backup is None:
            return "no_backup"
        if backup.name.endswith(".missing"):
            if not path.exists():
                return "unchanged"
            try:
                current = path.read_bytes()
            except OSError:
                return "kept"
            return "delete_file" if current == instruction._CREATED else "kept"
        try:
            data = backup.read_bytes()
            current = path.read_bytes() if path.exists() else None
            text = data.decode("utf-8")
        except (OSError, UnicodeError):
            return "kept"
        if current == data:
            return "unchanged"
        expected: set[bytes | None] = set()
        for source in {text, text.replace("\r\n", "\n").replace("\r", "\n")}:
            region = instruction._region(source)
            if region is None:
                if instruction.START in source or instruction.END in source:
                    return "kept"
                expected.add(instruction._append_stub(source).encode("utf-8"))
            else:
                start = source.index(region)
                before, after = source[:start], source[start + len(region) :]
                stub = instruction.STUB.replace("\n", instruction._line_ending(region))
                removed = before + after
                expected.add((before + stub + after).encode("utf-8"))
                expected.add(removed.encode("utf-8") if removed.strip() else None)
        return "restore_backup" if current in expected else "kept"

    def _inspect_agent_integration(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, tuple[str, ...], dict[str, Any]]:
        """Read-only inspection for assistant instruction connect/repair/disconnect/rollback."""
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        registration = load_bound_project(home, project)
        if registration is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = registration.project_id

        agent = _req_str(params, "agent", max_len=32).strip()
        if agent not in _SUPPORTED_INTEGRATION_AGENTS:
            raise OwlogError(
                Exit.USAGE,
                f"Assistant '{agent}' is not supported for managed project instructions.",
            )
        operation = _req_str(params, "operation", max_len=24).strip()
        if operation not in _INTEGRATION_OPERATIONS:
            raise _RpcError(
                ERR_INVALID_PARAMS,
                "Parameter 'operation' must be connect, repair, disconnect, or rollback.",
            )
        merge = _opt_bool(params, "merge", default=False)
        target_names = instruction.resolve_target_names((agent,))
        launcher = instruction.launcher_state()

        file_plans: list[dict[str, Any]] = []
        digest_files: list[dict[str, Any]] = []
        needs_merge_opt_in = False
        blocking_reason = ""

        for filename in target_names:
            path = project / filename
            file_info = self._inspect_instruction_file(project, filename)
            if is_link_or_reparse(path):
                current_sha = "symlink"
            elif path.is_file():
                current_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                current_sha = "absent"

            backups: list[Path] = []
            try:
                backups = instruction._list_backups(path)
            except OwlogError:
                backups = []
            latest_backup = backups[-1] if backups else None
            backup_name = latest_backup.name if latest_backup is not None else ""
            backup_sha = (
                hashlib.sha256(latest_backup.read_bytes()).hexdigest()
                if latest_backup is not None and latest_backup.is_file()
                else "none"
            )

            if operation in {"connect", "repair"}:
                planned_action, _, _ = instruction.managed_plans(project, merge=merge, names=(filename,))[0]
                if planned_action == "refuse-unmarked":
                    needs_merge_opt_in = True
                    blocking_reason = (
                        f"{filename} already exists with custom instructions and no Owlog markers. "
                        "Enable 'Append to existing file' to add Owlog's managed block while preserving your text."
                    )
                elif planned_action == "refuse-symlink":
                    blocking_reason = f"Refusing to modify symlinked file {filename}."
                elif planned_action == "refuse-broken":
                    blocking_reason = f"{filename} has incomplete Owlog markers. Fix or remove stray markers first."
                elif planned_action == "refuse-unreadable":
                    blocking_reason = f"{filename} is not readable UTF-8 text."
            elif operation == "disconnect":
                if is_link_or_reparse(path):
                    planned_action = "refuse-symlink"
                    blocking_reason = f"Refusing to modify symlinked file {filename}."
                elif not path.exists():
                    planned_action = "absent"
                else:
                    try:
                        text = path.read_bytes().decode("utf-8")
                    except (OSError, UnicodeError):
                        planned_action = "unchanged"
                    else:
                        region = instruction._region(text)
                        if region is None:
                            planned_action = "unchanged"
                        else:
                            start = text.find(instruction.START)
                            end = text.find(instruction.END)
                            kept = text[:start] + text[end + len(instruction.END) :]
                            planned_action = "delete_file" if kept.strip() == "" else "remove_region"
            else:  # rollback
                planned_action = self._simulate_rollback_action(path, latest_backup)
                if planned_action == "refuse-symlink":
                    blocking_reason = f"Refusing to modify symlinked file {filename}."

            readers = list(instruction.shared_readers(filename))
            other_readers = [h for h in readers if h != agent]
            file_plans.append(
                {
                    "filename": filename,
                    "current_state": file_info["state"],
                    "current_status": file_info["status"],
                    "planned_action": planned_action,
                    "has_user_content": file_info["has_user_content"],
                    "user_content_excerpt": file_info["user_content_excerpt"],
                    "backup_available": bool(latest_backup is not None),
                    "shared_readers": readers,
                    "other_affected_hosts": other_readers,
                }
            )
            digest_files.append(
                {
                    "filename": filename,
                    "current_sha256": current_sha,
                    "backup_name": backup_name,
                    "backup_sha256": backup_sha,
                    "planned_action": planned_action,
                }
            )

        if operation in {"connect", "repair"}:
            if launcher != "ok" and not blocking_reason:
                blocking_reason = "The local Owlog launcher is missing or not executable."
            can_apply = launcher == "ok" and not any(
                fp["planned_action"].startswith("refuse-") for fp in file_plans
            )
        elif operation == "disconnect":
            can_apply = not any(fp["planned_action"] == "refuse-symlink" for fp in file_plans)
        else:
            has_restorable = any(fp["planned_action"] in {"restore_backup", "delete_file"} for fp in file_plans)
            can_apply = has_restorable and not any(fp["planned_action"] == "refuse-symlink" for fp in file_plans)
            if not can_apply and not blocking_reason:
                blocking_reason = (
                    "No safe backup is available to restore (or the instruction file was edited after Owlog last updated it)."
                )

        affected_shared_files = [fp["filename"] for fp in file_plans if len(fp["shared_readers"]) > 1]
        all_shared_hosts = sorted({h for fp in file_plans if len(fp["shared_readers"]) > 1 for h in fp["shared_readers"]})
        other_shared_hosts = [h for h in all_shared_hosts if h != agent]
        will_modify_shared = any(
            fp["planned_action"] not in {"unchanged", "absent", "no_backup", "kept"}
            and len(fp["shared_readers"]) > 1
            for fp in file_plans
        )
        requires_shared_confirmation = bool(
            other_shared_hosts and will_modify_shared and operation in {"disconnect", "rollback"}
        )

        shared_warning = ""
        if other_shared_hosts and affected_shared_files:
            names_joined = ", ".join(_FRIENDLY_HOST_NAMES.get(h, h) for h in other_shared_hosts)
            files_joined = ", ".join(affected_shared_files)
            if operation == "disconnect":
                shared_warning = (
                    f"{files_joined} is shared with {names_joined}. Removing Owlog's managed block "
                    f"will also disconnect those assistants from this project while keeping your own text intact."
                )
            elif operation == "rollback":
                shared_warning = (
                    f"{files_joined} is shared with {names_joined}. Rolling back this file "
                    f"will also change or remove the managed block for those assistants."
                )
            else:
                shared_warning = (
                    f"{files_joined} is shared with {names_joined}. Updating it keeps one compact managed block "
                    f"shared cleanly without duplicating instructions."
                )

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "agent": agent,
            "operation": operation,
            "merge": merge,
            "launcher_state": launcher,
            "files": digest_files,
            "other_shared_hosts": other_shared_hosts,
            "requires_shared_confirmation": requires_shared_confirmation,
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload: dict[str, Any] = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "agent": agent,
            "operation": operation,
            "merge": merge,
            "launcher_state": launcher,
            "managed_region_chars": len(instruction.STUB),
            "managed_region_preview": instruction.STUB if operation in {"connect", "repair"} else "",
            "files": file_plans,
            "shared_impact": {
                "is_shared": bool(other_shared_hosts),
                "affected_files": affected_shared_files,
                "affected_hosts": all_shared_hosts,
                "other_hosts": other_shared_hosts,
                "requires_shared_confirmation": requires_shared_confirmation,
                "warning": shared_warning,
            },
            "needs_merge_opt_in": needs_merge_opt_in,
            "can_apply": can_apply,
            "blocking_reason": blocking_reason,
            "enrollment_note": (
                "Connecting writes project-local instructions only. It does not launch assistants "
                "or prove that an assistant has loaded the file in a live session."
            ),
            "live_verified_note": _LIVE_VERIFIED_NOTES.get(agent, ""),
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, project_id, target_names, payload

    def _agents_integration_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "agent", "operation", "merge", "home"}))
        _, _, _, _, _, payload = self._inspect_agent_integration(params)
        return payload

    def _agents_integration_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        _check_allowed_params(
            params,
            frozenset(
                {
                    "project_path",
                    "agent",
                    "operation",
                    "merge",
                    "acknowledge_shared_impact",
                    "home",
                    "expected_preview_digest",
                }
            ),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")
        ack_shared = _opt_bool(params, "acknowledge_shared_impact", default=False)

        preview_params = {
            k: v
            for k, v in params.items()
            if k not in {"expected_preview_digest", "acknowledge_shared_impact"}
        }
        project, home, home_source, project_id, target_names, preview = self._inspect_agent_integration(preview_params)
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "Instruction files changed since preview. Please review the updated changes before confirming.",
                {"category": "stale_preview"},
            )
        if not preview["can_apply"]:
            raise OwlogError(
                Exit.USAGE,
                preview["blocking_reason"] or "Cannot apply this integration change in its current state.",
            )
        if preview["shared_impact"]["requires_shared_confirmation"] and not ack_shared:
            raise OwlogError(
                Exit.USAGE,
                "Explicit confirmation of shared instruction file impact is required before changing or removing a shared file.",
            )

        operation = preview["operation"]
        merge = bool(preview["merge"])
        ensure_home(home)
        with exclusive(home):
            _, _, _, _, locked_names, locked_preview = self._inspect_agent_integration(preview_params)
            if locked_preview["preview_digest"] != expected_digest:
                raise _RpcError(
                    ERR_STALE_PREVIEW,
                    "Instruction files changed before the update could complete. Please review a fresh preview.",
                    {"category": "stale_preview"},
                )
            if operation in {"connect", "repair"}:
                raw_results = instruction.apply_managed(project, merge=merge, names=locked_names)
            elif operation == "disconnect":
                raw_results = instruction.remove_managed(project, names=locked_names)
            else:
                raw_results = instruction.rollback_managed(project, names=locked_names)

            results = [{"filename": name, "outcome": outcome} for name, outcome in raw_results]
            writes = any(outcome not in {"unchanged", "absent", "no-backup", "kept"} for _, outcome in raw_results)
            if writes:
                audit_append(
                    home,
                    command=f"desktop-agents-{operation}",
                    project_id=project_id,
                    record_id=None,
                    title=f"{preview['agent']}:{operation}",
                    paths=[name for name, _ in raw_results],
                    exit_code=Exit.OK,
                    actor="user",
                )
        return {
            "status": "applied" if writes else "unchanged",
            "agent": preview["agent"],
            "operation": operation,
            "project_id": project_id,
            "project_path": preview["project_path"],
            "home": str(home),
            "home_source": home_source,
            "results": results,
            "writes": writes,
        }

    def _inspect_hook_manage(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, dict[str, Any]]:
        """Read-only inspection for project-local lifecycle hook enable/disable."""
        from owlog import hooks as hooks_mod

        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        registration = load_bound_project(home, project)
        if registration is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = registration.project_id

        agent = _req_str(params, "agent", max_len=32).strip()
        if agent not in _SUPPORTED_INTEGRATION_AGENTS:
            raise OwlogError(
                Exit.USAGE,
                f"Assistant '{agent}' is not supported for project-local lifecycle hooks.",
            )
        operation = _req_str(params, "operation", max_len=16).strip()
        if operation not in _HOOK_OPERATIONS:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'operation' must be enable or disable.")

        canonical_proj = canonical_project_path(project)
        if agent not in _HOOK_SUPPORTED_AGENTS:
            reason = (
                "Gemini CLI automatic hooks remain disabled until local live verification is completed. "
                "Use manual resume (owlog resume --include-observed)."
                if agent == "gemini"
                else "Codex Desktop uses manual handoff only; automatic lifecycle hooks are not supported."
            )
            digest_input = {
                "project_path": canonical_proj,
                "project_id": project_id,
                "home": str(home),
                "agent": agent,
                "operation": operation,
                "supported": False,
            }
            preview_digest = hashlib.sha256(
                json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            return (
                project,
                home,
                home_source,
                project_id,
                {
                    "project_path": canonical_proj,
                    "project_id": project_id,
                    "home": str(home),
                    "home_source": home_source,
                    "agent": agent,
                    "operation": operation,
                    "supported": False,
                    "status": "manual",
                    "planned_action": "unsupported",
                    "hook_file": None,
                    "events": [],
                    "has_existing_config": False,
                    "configuration_preview": "",
                    "can_apply": False,
                    "blocking_reason": reason,
                    "global_config_note": "Global assistant settings are never modified.",
                    "live_verified_note": _LIVE_VERIFIED_NOTES.get(agent, ""),
                    "preview_digest": preview_digest,
                    "writes": False,
                },
            )

        rel_path = str(hooks_mod._FILES[agent])
        target = hooks_mod._target(project, agent)
        current_bytes: bytes | None = None
        if target.exists():
            if is_link_or_reparse(target) or not target.is_file():
                current_sha = "invalid"
            else:
                current_bytes = target.read_bytes()
                current_sha = hooks_mod._sha(current_bytes)
        else:
            current_sha = "absent"

        snapshot = hooks_mod._load_snapshot(home, project_id, agent)
        snapshot_sha = (
            hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            if snapshot is not None
            else "absent"
        )

        blocking_reason = ""
        config_preview = ""
        events: list[str] = []
        status = "absent"
        planned_action = "unchanged"
        can_apply = False

        if operation == "enable":
            rep = hooks_mod.manage(home, project, agent, "preview", "")
            status = str(rep.get("status", "unavailable"))
            events = list(rep.get("events", []))
            err = sanitize_error_text(str(rep.get("error", "")))
            if rep.get("configuration") is not None:
                config_preview = json.dumps(rep["configuration"], indent=2, sort_keys=True)
            relocated = (
                snapshot is not None
                and current_bytes is not None
                and hooks_mod._sha(current_bytes) == snapshot.get("written_sha256")
                and status != "managed"
            )
            if relocated:
                status = "conflict"
                planned_action = "relocated_launcher"
                blocking_reason = (
                    "This hook file was written by OwlogBrain from a previous app or launcher location. "
                    "Disable automatic handoff first to restore cleanly, then re-enable from this location."
                )
                can_apply = False
            elif status == "conflict":
                planned_action = "conflict_preserved"
                blocking_reason = err or "Existing hook configuration has a conflict and was preserved."
                can_apply = False
            elif status == "managed":
                planned_action = "unchanged"
                can_apply = True
            else:
                planned_action = "merge_existing" if current_bytes is not None else "create_hook_file"
                can_apply = True
        else:  # disable
            rep = hooks_mod.manage(home, project, agent, "status", "")
            status = str(rep.get("status", "unavailable"))
            events = list(rep.get("events", []))
            fresh = hooks_mod._document(project, agent)
            if current_bytes is None and snapshot is None:
                planned_action = "already_disabled"
                can_apply = False
                blocking_reason = "Automatic handoff hooks are not currently installed for this assistant."
            elif snapshot is not None:
                if current_bytes is not None and hooks_mod._sha(current_bytes) == snapshot.get("written_sha256"):
                    planned_action = "restore_previous_config" if snapshot.get("existed") else "delete_hook_file"
                    can_apply = True
                else:
                    planned_action = "conflict_preserved"
                    can_apply = False
                    blocking_reason = (
                        "The hook configuration file was modified after Owlog installed it. "
                        "Owlog preserved your edits rather than overwriting them."
                    )
            elif current_bytes == hooks_mod._encode(fresh):
                planned_action = "delete_hook_file"
                can_apply = True
            else:
                planned_action = "conflict_preserved"
                can_apply = False
                blocking_reason = "No Owlog rollback snapshot exists for this hook file. Existing settings were preserved."

        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "agent": agent,
            "operation": operation,
            "supported": True,
            "hook_file": rel_path,
            "current_sha256": current_sha,
            "snapshot_sha256": snapshot_sha,
            "status": status,
            "planned_action": planned_action,
            "config_sha256": hashlib.sha256(config_preview.encode("utf-8")).hexdigest(),
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload: dict[str, Any] = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "agent": agent,
            "operation": operation,
            "supported": True,
            "status": status,
            "planned_action": planned_action,
            "hook_file": rel_path,
            "events": events,
            "has_existing_config": current_bytes is not None,
            "configuration_preview": config_preview,
            "can_apply": can_apply,
            "blocking_reason": blocking_reason,
            "global_config_note": (
                "Existing non-Owlog settings in this project file will be preserved with a rollback snapshot. "
                "Global assistant settings are never modified."
                if current_bytes is not None
                else "Writes a project-local hook file only. Global assistant settings are never modified."
            ),
            "live_verified_note": _LIVE_VERIFIED_NOTES.get(agent, ""),
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, project_id, payload

    def _hooks_manage_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "agent", "operation", "home"}))
        _, _, _, _, payload = self._inspect_hook_manage(params)
        return payload

    def _hooks_manage_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        _check_allowed_params(
            params,
            frozenset({"project_path", "agent", "operation", "home", "expected_preview_digest"}),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_preview_digest"}
        project, home, home_source, project_id, preview = self._inspect_hook_manage(preview_params)
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "The hook configuration changed since preview. Please review the updated preview.",
                {"category": "stale_preview"},
            )
        if not preview["supported"] or not preview["can_apply"]:
            raise OwlogError(
                Exit.USAGE,
                preview["blocking_reason"] or "Automatic hooks cannot be changed for this assistant in its current state.",
            )

        from owlog import hooks as hooks_mod

        operation = preview["operation"]
        hook_action = "apply" if operation == "enable" else "remove"
        ensure_home(home)
        report = hooks_mod.manage(home, project, preview["agent"], hook_action, "explicit")
        writes = bool(report.get("writes"))
        if writes:
            audit_append(
                home,
                command=f"desktop-hooks-{operation}",
                project_id=project_id,
                record_id=None,
                title=f"{preview['agent']}:{operation}",
                paths=[preview["hook_file"]] if preview.get("hook_file") else [],
                exit_code=Exit.OK,
                actor="user",
            )
        return {
            "status": str(report.get("status", "absent")),
            "agent": preview["agent"],
            "operation": operation,
            "project_id": project_id,
            "project_path": preview["project_path"],
            "home": str(home),
            "home_source": home_source,
            "hook_file": preview["hook_file"],
            "events": list(report.get("events", [])),
            "writes": writes,
        }

    def _memory_list(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "include_global", "include_observed", "include_superseded", "limit"}),
        )
        raw_project = _opt_str(params, "project_path")
        include_global = _opt_bool(params, "include_global", default=False)
        include_observed = _opt_bool(params, "include_observed", default=True)
        include_superseded = _opt_bool(params, "include_superseded", default=False)
        limit = _opt_int(params, "limit", default=50, minimum=1, maximum=200)
        assert limit is not None

        project = _resolve_project_dir(raw_project) if raw_project is not None else None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            result: dict[str, Any] = {
                "home": str(home),
                "home_source": home_source,
                "project_id": None,
                "records": [],
                "counts": {"confirmed": 0, "observed": 0, "global": 0, "superseded": 0},
                "writes": False,
            }
            if include_superseded:
                result["superseded_records"] = []
            return result

        audited = confirmed_ids(home)
        project_id: str | None = None
        collected = []
        collected_superseded = []
        counts = {"confirmed": 0, "observed": 0, "global": 0, "superseded": 0}

        if project is not None:
            registration = load_bound_project(home, project)
            if registration is None:
                raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
            project_id = registration.project_id
            pscan = read_memory(project_memory(home, project_id), "project", audited, home=home)
            counts["confirmed"] = len(pscan.active)
            counts["observed"] = len(pscan.observed)
            counts["superseded"] += len(pscan.superseded)
            collected.extend(pscan.active)
            if include_observed:
                collected.extend(pscan.observed)
            if include_superseded:
                collected_superseded.extend(pscan.superseded)

        if include_global or project is None:
            gscan = read_memory(global_memory(home), "global", audited, home=home)
            counts["global"] = len(gscan.active) + (len(gscan.observed) if include_observed else 0)
            counts["superseded"] += len(gscan.superseded)
            collected.extend(gscan.active)
            if include_observed:
                collected.extend(gscan.observed)
            if include_superseded:
                collected_superseded.extend(gscan.superseded)

        def _serialize_record(rec) -> dict[str, Any]:
            return {
                "id": rec.id,
                "type": rec.type,
                "scope": rec.scope,
                "title": rec.title,
                "created": rec.created,
                "updated": rec.updated,
                "source": rec.source,
                "trust": rec.trust,
                "tags": list(rec.tags),
                "files": list(rec.files),
                "supersedes": list(rec.supersedes),
                "valid_to": rec.valid_to,
                "body": rec.body,
                "untrusted": True,
            }

        collected.sort(key=lambda rec: (rec.updated, rec.created, rec.id), reverse=True)
        records = [_serialize_record(rec) for rec in collected[:limit]]
        payload: dict[str, Any] = {
            "home": str(home),
            "home_source": home_source,
            "project_id": project_id,
            "records": records,
            "counts": counts,
            "writes": False,
        }
        if include_superseded:
            collected_superseded.sort(key=lambda rec: (rec.updated, rec.created, rec.id), reverse=True)
            payload["superseded_records"] = [_serialize_record(rec) for rec in collected_superseded[:limit]]
        return payload

    def _memory_recall(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset(
                {
                    "query",
                    "project_path",
                    "home",
                    "global_only",
                    "include_global",
                    "strict",
                    "include_observed",
                    "budget_chars",
                    "max_records",
                }
            ),
        )
        query = _req_str(params, "query", max_len=MAX_QUERY_CHARS)
        if looks_like_credential(query):
            raise OwlogError(Exit.SECRET, SECRET_MESSAGE)

        global_only = _opt_bool(params, "global_only", default=False)
        include_global = _opt_bool(params, "include_global", default=False)
        strict = _opt_bool(params, "strict", default=False)
        include_observed = _opt_bool(params, "include_observed", default=False)
        budget_chars = _opt_int(params, "budget_chars", default=3200, minimum=200, maximum=20000)
        max_records = _opt_int(params, "max_records", default=None, minimum=1, maximum=50)
        assert budget_chars is not None

        if global_only and include_global:
            raise OwlogError(Exit.USAGE, "Use either global_only or include_global.")

        raw_project = _opt_str(params, "project_path")
        if not global_only and raw_project is None:
            raise _RpcError(
                ERR_INVALID_PARAMS,
                "Parameter 'project_path' is required unless 'global_only' is true.",
            )

        project = _resolve_project_dir(raw_project) if raw_project is not None else None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.INDEX, "Memory home does not exist.")

        project_id: str | None = None
        if not global_only:
            assert project is not None
            registration = load_bound_project(home, project)
            if registration is None:
                raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
            project_id = registration.project_id

        result = run_recall(
            home,
            query,
            project_id=project_id,
            global_only=global_only,
            include_global=include_global,
            budget=budget_chars,
            strict=strict,
            include_observed=include_observed,
            max_records=max_records,
            project_root=project if project_id is not None else None,
        )
        return {
            "home": str(home),
            "home_source": home_source,
            "project_id": project_id,
            "scope": result.scope,
            "records": result.records,
            "chars": result.chars,
            "token_estimate": result.token_estimate,
            "budget_chars": result.budget_chars,
            "budget_exceeded": result.budget_exceeded,
            "latency_ms": result.latency_ms,
            "sqlite_bytes": result.sqlite_bytes,
            "included_ids": list(result.included_ids),
            "verified_files": list(result.verified_files),
            "stale_refs": list(result.stale_refs),
            "unverified_claims": list(result.unverified_claims),
            "text": result.text,
            "writes": False,
        }

    @staticmethod
    def _opt_str_list(
        params: dict[str, Any],
        key: str,
        *,
        max_items: int = 16,
        max_item_len: int = 400,
    ) -> list[str]:
        raw = params.get(key)
        if raw is None:
            return []
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must be an array of strings.")
        cleaned: list[str] = []
        for item in raw:
            if "\x00" in item:
                raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' must not contain null bytes.")
            stripped = item.strip()
            if not stripped:
                continue
            if len(stripped) > max_item_len:
                raise _RpcError(
                    ERR_INVALID_PARAMS,
                    f"An entry in '{key}' exceeds maximum length ({max_item_len}).",
                )
            cleaned.append(stripped)
        if len(cleaned) > max_items:
            raise _RpcError(ERR_INVALID_PARAMS, f"Parameter '{key}' accepts at most {max_items} items.")
        return cleaned

    def _inspect_memory_save(
        self,
        params: dict[str, Any],
        *,
        allow_stale_target: bool = False,
    ) -> tuple[Path | None, Path, str, str | None, dict[str, Any]]:
        """Validate and preview one memory creation or supersede. Never writes to disk."""
        scope = _req_str(params, "scope", max_len=16)
        if scope not in {"project", "global"}:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'scope' must be 'project' or 'global'.")
        type_name = _req_str(params, "type", max_len=32)
        if type_name not in MEMORY_TYPES:
            raise _RpcError(
                ERR_INVALID_PARAMS,
                "Parameter 'type' must be preference, decision, fact, checkpoint, or question.",
            )
        title = _req_str(params, "title", max_len=MAX_TITLE_CHARS)
        body = _req_str(params, "body", max_len=MAX_BODY_CHARS)
        tags = self._opt_str_list(params, "tags", max_items=16, max_item_len=32)
        files = self._opt_str_list(params, "files", max_items=16, max_item_len=200)
        supersedes = _opt_str(params, "supersedes", max_len=64)
        source = _opt_str(params, "source", max_len=16) or "user"
        if source != "user":
            raise _RpcError(ERR_INVALID_PARAMS, "Desktop memory creation only supports user-authored notes.")

        raw_project = _opt_str(params, "project_path")
        if scope == "project" and raw_project is None:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'project_path' is required for project memory.")
        if scope == "global" and files:
            raise OwlogError(Exit.USAGE, "Project file references are only allowed on project-scoped notes.")

        project = _resolve_project_dir(raw_project) if (scope == "project" and raw_project is not None) else None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)

        validate_new(title, body, type_name, tags)
        if looks_like_credential(title, body, *tags, *files):
            raise OwlogError(Exit.SECRET, SECRET_MESSAGE)

        validated_files: tuple[str, ...] = ()
        if files:
            from owlog.evidence import validate_file_refs

            validated_files = validate_file_refs(files, project_root=project)

        project_id: str | None = None
        if scope == "project":
            assert project is not None
            if not home.exists():
                raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
            registration = load_bound_project(home, project)
            if registration is None:
                raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
            project_id = registration.project_id

        mem_dir = project_memory(home, project_id) if scope == "project" and project_id else global_memory(home)
        if mem_dir.exists():
            refuse_symlinks_under_home(home, mem_dir)

        supersedes_target: dict[str, Any] | None = None
        supersedes_file_sha = "absent"
        supersedes_active = supersedes is None
        trust_transition = "new_confirmed"
        duplicate_record_id: str | None = None

        if home.exists():
            audited = confirmed_ids(home)
            scan = read_memory(mem_dir, scope, audited, home=home)
            body_digest = content_hash(body)
            for existing in scan.active:
                if existing.content_hash == body_digest:
                    duplicate_record_id = existing.id
                    break
            if supersedes is not None:
                require_record_id(supersedes)
                old_path = safe_child(mem_dir, f"{supersedes}.md")
                if is_link_or_reparse(old_path):
                    raise OwlogError(Exit.PATH, "Refusing symlinked memory record.")
                if not old_path.is_file():
                    if not allow_stale_target:
                        raise OwlogError(Exit.PATH, "The note you are trying to update was not found.")
                else:
                    verify_memory_path(home, old_path)
                    with open_verified_read(home, old_path) as stream:
                        raw_old = stream.read()
                    supersedes_file_sha = hashlib.sha256(raw_old).hexdigest()
                    active_by_id = {rec.id: rec for rec in (*scan.active, *scan.observed)}
                    target = active_by_id.get(supersedes)
                    if target is None:
                        if not allow_stale_target:
                            raise OwlogError(
                                Exit.USAGE,
                                "Only an active note can be updated; this version was already superseded.",
                            )
                    else:
                        supersedes_active = True
                        supersedes_target = {
                            "id": target.id,
                            "title": target.title,
                            "type": target.type,
                            "source": target.source,
                            "trust": target.trust,
                            "updated": target.updated,
                        }
                        trust_transition = (
                            "explicit_user_confirmation"
                            if target.trust != "confirmed"
                            else "supersede_confirmed"
                        )
        elif supersedes is not None and not allow_stale_target:
            raise OwlogError(Exit.PATH, "The note you are trying to update was not found.")

        planned_changes: list[str] = []
        if duplicate_record_id is not None:
            planned_changes.append(f"Existing identical note ({duplicate_record_id}) already stored; no duplicate will be created.")
        else:
            if not home.exists():
                planned_changes.append("Create local OwlogBrain memory folder")
            planned_changes.append(
                f"Save new confirmed {scope} note as local Markdown and update local search index"
            )
            if supersedes_target is not None:
                planned_changes.append(
                    f"Mark previous version ({supersedes_target['id']}) as superseded while keeping it in history"
                )

        canonical_proj = canonical_project_path(project) if project is not None else ""
        digest_input = {
            "scope": scope,
            "project_path": canonical_proj,
            "project_id": project_id or "global",
            "home": str(home),
            "home_exists": home.exists(),
            "type": type_name,
            "title": title,
            "body_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "tags": tags,
            "files": list(validated_files),
            "source": source,
            "supersedes": supersedes or "",
            "supersedes_active": supersedes_active,
            "supersedes_file_sha": supersedes_file_sha,
            "duplicate_record_id": duplicate_record_id or "",
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload: dict[str, Any] = {
            "scope": scope,
            "project_path": canonical_proj or None,
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "type": type_name,
            "title": title,
            "body": body,
            "tags": tags,
            "files": list(validated_files),
            "source": source,
            "trust": "confirmed",
            "supersedes": supersedes,
            "supersedes_target": supersedes_target,
            "trust_transition": trust_transition,
            "duplicate_record_id": duplicate_record_id,
            "planned_changes": planned_changes,
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, project_id, payload

    def _memory_save_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"scope", "project_path", "home", "type", "title", "body", "tags", "files", "supersedes", "source"}),
        )
        _, _, _, _, payload = self._inspect_memory_save(params)
        return payload

    def _memory_save_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        _check_allowed_params(
            params,
            frozenset(
                {
                    "scope",
                    "project_path",
                    "home",
                    "type",
                    "title",
                    "body",
                    "tags",
                    "files",
                    "supersedes",
                    "source",
                    "expected_preview_digest",
                }
            ),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_preview_digest"}
        project, home, home_source, project_id, preview = self._inspect_memory_save(
            preview_params,
            allow_stale_target=True,
        )
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "The note or existing memory changed since preview. Please review the updated preview.",
                {"category": "stale_preview"},
            )
        if preview["supersedes"] is not None and preview["supersedes_target"] is None:
            raise OwlogError(
                Exit.USAGE,
                "Only an active note can be updated; this version was already superseded.",
            )

        ensure_home(home)
        result = store_remember(
            home,
            scope=preview["scope"],
            project_id=project_id,
            type_name=preview["type"],
            title=preview["title"],
            body=preview["body"],
            tags=list(preview["tags"]),
            supersedes=preview["supersedes"],
            source="user",
            files=list(preview["files"]),
            project_root=project,
        )
        status_label = "dedup" if result.dedup else ("superseded" if preview["supersedes"] else "created")
        return {
            "status": status_label,
            "record_id": result.record_id,
            "dedup": result.dedup,
            "scope": preview["scope"],
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "source": "user",
            "trust": "confirmed",
            "superseded_id": preview["supersedes"],
            "writes": not result.dedup,
        }

    def _checkpoint_list(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "home"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        hist = checkpoint.history(home, project)
        latest_cp = checkpoint.latest(home, project)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project),
            "history": hist,
            "latest": latest_cp,
            "writes": False,
        }

    def _checkpoint_latest(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "home", "budget_chars"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        budget_chars = _opt_int(
            params,
            "budget_chars",
            default=checkpoint.DEFAULT_BUDGET,
            minimum=400,
            maximum=8000,
        )
        assert budget_chars is not None
        report = checkpoint.latest(home, project, budget=budget_chars)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project),
            "checkpoint": report,
            "writes": False,
        }

    def _checkpoint_get(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "checkpoint_id", "home"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        cp_id = _req_str(params, "checkpoint_id", max_len=64)
        if not RECORD_ID_RE.fullmatch(cp_id):
            raise _RpcError(ERR_INVALID_PARAMS, "Invalid checkpoint identifier.")
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        project_id = path_project_id(project)
        cp_root = checkpoint_dir(home, project_id)
        items_dir = cp_root / "items"
        target = safe_child(items_dir, f"{cp_id}.json")
        if is_link_or_reparse(target) or not target.is_file():
            raise OwlogError(Exit.PATH, "Checkpoint record was not found.")
        refuse_symlinks_under_home(home, target)
        verify_memory_path(home, target)
        with open_verified_read(home, target) as stream:
            record = json.loads(stream.read().decode("utf-8"))
        if not isinstance(record, dict) or not checkpoint._valid_record(record, project_id, cp_id):
            raise OwlogError(Exit.PATH, "Checkpoint record is unreadable or invalid.")
        current_ptr = checkpoint._pointer(home, project_id)
        is_current = bool(
            current_ptr
            and not current_ptr.get("invalid")
            and current_ptr.get("checkpoint_id") == cp_id
        )
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project),
            "project_id": project_id,
            "is_current": is_current,
            "checkpoint": record,
            "writes": False,
        }

    def _inspect_checkpoint_save(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, dict[str, Any]]:
        """Validate and preview a new semantic checkpoint without writing."""
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        registration = load_bound_project(home, project)
        if registration is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = registration.project_id

        phase = _opt_str(params, "phase", max_len=checkpoint.MAX_ITEM_CHARS, allow_empty=True) or ""
        task = _opt_str(params, "task", max_len=checkpoint.MAX_TASK_CHARS, allow_empty=True) or ""
        next_action = _opt_str(params, "next_action", max_len=checkpoint.MAX_ITEM_CHARS, allow_empty=True) or ""
        if not task.strip():
            raise _RpcError(ERR_INVALID_PARAMS, "Current task is required to save a checkpoint.")

        completed = self._opt_str_list(params, "completed", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        incomplete = self._opt_str_list(params, "incomplete", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        pending = self._opt_str_list(params, "pending", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        approved = self._opt_str_list(params, "approved", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        blockers = self._opt_str_list(params, "blockers", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        files = self._opt_str_list(params, "files", max_items=checkpoint.MAX_ITEMS, max_item_len=200)
        architecture = self._opt_str_list(params, "architecture", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        bugs = self._opt_str_list(params, "bugs", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        test_commands = self._opt_str_list(params, "test_commands", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        test_results = self._opt_str_list(params, "test_results", max_items=checkpoint.MAX_ITEMS, max_item_len=checkpoint.MAX_ITEM_CHARS)
        agent = _opt_str(params, "agent", max_len=32, allow_empty=True) or "unknown"
        if agent not in checkpoint._AGENTS:
            raise _RpcError(ERR_INVALID_PARAMS, "Unsupported source agent label.")

        # Reuse exact checkpoint module validation & secret refusal before previewing.
        normalized = {
            "phase": checkpoint._short(phase, "phase") or "unknown",
            "current_task": checkpoint._short(task, "task", limit=checkpoint.MAX_TASK_CHARS) or "unknown",
            "completed": checkpoint._items(completed, "completed"),
            "incomplete": checkpoint._items(incomplete, "incomplete"),
            "pending_decisions": checkpoint._items(pending, "pending decision"),
            "approved_decisions": [
                {"text": item, "provenance": "caller-reported"}
                for item in checkpoint._items(approved, "approved decision")
            ],
            "blockers": checkpoint._items(blockers, "blocker"),
            "architecture_decisions": checkpoint._items(architecture, "architecture decision"),
            "known_bugs": checkpoint._items(bugs, "bug"),
            "test_commands": checkpoint._items(test_commands, "test command"),
            "test_results": [checkpoint._result(item) for item in checkpoint._items(test_results, "test result")],
            "next_action": checkpoint._short(next_action, "next action") or "unknown",
            "agent_source": agent,
        }
        checkpoint._refuse_secrets(normalized, files)
        if checkpoint._input_size(normalized) > checkpoint.MAX_INPUT_CHARS:
            raise OwlogError(Exit.USAGE, "Checkpoint input is larger than the cap.")

        file_fingerprints = [checkpoint._fingerprint(project, relative) for relative in checkpoint._items(files, "file")]
        git_state = checkpoint._git_facts(project)

        cp_root = checkpoint_dir(home, project_id)
        cur_file = cp_root / "current.json"
        current_pointer_sha = "absent"
        previous_checkpoint_id: str | None = None
        if cur_file.is_file() and not is_link_or_reparse(cur_file):
            verify_memory_path(home, cur_file)
            with open_verified_read(home, cur_file) as stream:
                raw_ptr = stream.read()
            current_pointer_sha = hashlib.sha256(raw_ptr).hexdigest()
            ptr = checkpoint._pointer(home, project_id)
            if ptr and not ptr.get("invalid"):
                previous_checkpoint_id = ptr.get("checkpoint_id")

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "normalized": normalized,
            "files": files,
            "file_fingerprints": file_fingerprints,
            "git_commit": git_state.get("commit", ""),
            "git_branch": git_state.get("branch", ""),
            "git_status": git_state.get("status", ""),
            "git_dirty_fingerprint": git_state.get("dirty_fingerprint", ""),
            "current_pointer_sha": current_pointer_sha,
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        planned_changes = [
            "Save a new semantic checkpoint record in your local OwlogBrain history",
            "Update the active project checkpoint pointer (previous checkpoints remain in history)",
        ]
        payload: dict[str, Any] = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "phase": normalized["phase"],
            "current_task": normalized["current_task"],
            "completed": normalized["completed"],
            "incomplete": normalized["incomplete"],
            "pending_decisions": normalized["pending_decisions"],
            "approved_decisions": [item["text"] for item in normalized["approved_decisions"]],
            "blockers": normalized["blockers"],
            "architecture_decisions": normalized["architecture_decisions"],
            "known_bugs": normalized["known_bugs"],
            "test_commands": normalized["test_commands"],
            "test_results": test_results,
            "next_action": normalized["next_action"],
            "agent_source": agent,
            "files": files,
            "relevant_files": file_fingerprints,
            "git": git_state,
            "previous_checkpoint_id": previous_checkpoint_id,
            "tests_executed": False,
            "mechanical_preserved_note": (
                "Repository Git metadata is captured automatically and kept separate from your semantic summary. "
                "OwlogBrain does not execute test commands."
            ),
            "planned_changes": planned_changes,
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, project_id, payload

    def _checkpoint_save_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset(
                {
                    "project_path",
                    "home",
                    "phase",
                    "task",
                    "completed",
                    "incomplete",
                    "pending",
                    "approved",
                    "blockers",
                    "files",
                    "architecture",
                    "bugs",
                    "test_commands",
                    "test_results",
                    "next_action",
                    "agent",
                }
            ),
        )
        _, _, _, _, payload = self._inspect_checkpoint_save(params)
        return payload

    def _checkpoint_save_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        _check_allowed_params(
            params,
            frozenset(
                {
                    "project_path",
                    "home",
                    "phase",
                    "task",
                    "completed",
                    "incomplete",
                    "pending",
                    "approved",
                    "blockers",
                    "files",
                    "architecture",
                    "bugs",
                    "test_commands",
                    "test_results",
                    "next_action",
                    "agent",
                    "expected_preview_digest",
                }
            ),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_preview_digest"}
        project, home, home_source, project_id, preview = self._inspect_checkpoint_save(preview_params)
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "The repository or latest checkpoint changed since preview. Please refresh the preview.",
                {"category": "stale_preview"},
            )

        saved = checkpoint.save(
            home,
            project,
            phase=preview["phase"] if preview["phase"] != "unknown" else "",
            task=preview["current_task"],
            completed=list(preview["completed"]),
            incomplete=list(preview["incomplete"]),
            pending=list(preview["pending_decisions"]),
            approved=list(preview["approved_decisions"]),
            blockers=list(preview["blockers"]),
            files=list(preview["files"]),
            architecture=list(preview["architecture_decisions"]),
            bugs=list(preview["known_bugs"]),
            test_commands=list(preview["test_commands"]),
            test_results=list(preview["test_results"]),
            next_action=preview["next_action"] if preview["next_action"] != "unknown" else "",
            agent="" if preview["agent_source"] == "unknown" else preview["agent_source"],
        )
        return {
            "status": "saved",
            "checkpoint_id": saved["checkpoint_id"],
            "project_id": project_id,
            "project_path": preview["project_path"],
            "home": str(home),
            "home_source": home_source,
            "phase": saved["phase"],
            "current_task": saved["current_task"],
            "created_at": saved["created_at"],
            "tests_executed": False,
            "writes": True,
        }

    def _checkpoint_resume(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "include_observed", "budget_chars", "recipient"}),
        )
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        include_observed = _opt_bool(params, "include_observed", default=False)
        budget_chars = _opt_int(
            params,
            "budget_chars",
            default=resume.DEFAULT_BUDGET,
            minimum=resume.MIN_BUDGET,
            maximum=resume.MAX_BUDGET,
        )
        assert budget_chars is not None
        recipient = _opt_str(params, "recipient", max_len=32)
        report = resume.build(
            home,
            project,
            home_source=home_source,
            budget=budget_chars,
            recipient=recipient,
            include_observed=include_observed,
        )
        rendered = resume.render(report, as_json=False, budget=budget_chars)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project),
            "resume": report,
            "text": rendered,
            "writes": False,
        }

    def _discover_offline(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "task", "categories", "profile"}),
        )
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        task = _req_str(params, "task", max_len=2000)
        profile = _opt_str(params, "profile", max_len=32) or "quick"
        if profile not in unified.PROFILES:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'profile' must be quick, standard, or deep.")

        raw_cats = params.get("categories")
        categories: tuple[str, ...] = ()
        if raw_cats is not None:
            if not isinstance(raw_cats, list) or not all(isinstance(c, str) for c in raw_cats):
                raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'categories' must be an array of strings.")
            if any(c not in unified.CATEGORIES for c in raw_cats):
                raise _RpcError(ERR_INVALID_PARAMS, "Categories must be skills, mcp, or repos.")
            categories = tuple(dict.fromkeys(raw_cats))

        report = unified.analyze(
            home,
            project,
            task=task,
            online=False,
            categories=categories,
            profile=profile,
        )
        rendered = unified.render(report)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project),
            "online": False,
            "report": report,
            "text": rendered,
            "writes": False,
        }

    def _parse_discover_categories(self, params: dict[str, Any]) -> tuple[str, ...]:
        raw_cats = params.get("categories")
        if raw_cats is None:
            return ()
        if not isinstance(raw_cats, list) or not all(isinstance(c, str) for c in raw_cats):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'categories' must be an array of strings.")
        if any(c not in unified.CATEGORIES for c in raw_cats):
            raise _RpcError(ERR_INVALID_PARAMS, "Categories must be skills, mcp, or repos.")
        return tuple(dict.fromkeys(raw_cats))

    def _inspect_online_discovery_plan(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, tuple[str, ...], str, str, dict[str, Any]]:
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        task = _req_str(params, "task", max_len=2000)
        profile = _opt_str(params, "profile", max_len=32) or "quick"
        if profile not in unified.PROFILES:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'profile' must be quick, standard, or deep.")
        categories = self._parse_discover_categories(params)
        agent = _opt_str(params, "agent", max_len=32, allow_empty=True) or ""

        plan = unified.preview_online_plan(
            home,
            project,
            task=task,
            categories=categories,
            profile=profile,
            agent=agent,
        )
        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "profile": profile,
            "categories": list(categories) if categories else list(unified.CATEGORIES),
            "agent": agent,
            "online_needed": plan["online_needed"],
            "services": plan["services"],
            "transmitted_terms": plan["transmitted_terms"],
        }
        plan_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        payload = {
            **plan,
            "project_path": canonical_proj,
            "home": str(home),
            "home_source": home_source,
            "plan_digest": plan_digest,
        }
        return project, home, home_source, task, categories, profile, agent, payload

    def _discover_online_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "task", "categories", "profile", "agent"}),
        )
        _, _, _, _, _, _, _, payload = self._inspect_online_discovery_plan(params)
        return payload

    def _discover_online_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_online:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Online discovery is disabled in offline-only mode.")
        _check_allowed_params(
            params,
            frozenset(
                {"project_path", "home", "task", "categories", "profile", "agent", "expected_plan_digest"}
            ),
        )
        expected_digest = _req_str(params, "expected_plan_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_plan_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_plan_digest"}
        project, home, home_source, task, categories, profile, agent, plan = self._inspect_online_discovery_plan(
            preview_params
        )
        if plan["plan_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "The discovery plan changed since consent preview. Please review and approve the updated plan.",
                {"category": "stale_preview"},
            )

        if not plan["online_needed"]:
            report = unified.analyze(
                home,
                project,
                task=task,
                online=False,
                categories=categories,
                profile=profile,
                agent=agent,
            )
            rendered = unified.render(report)
            return {
                "home": str(home),
                "home_source": home_source,
                "project_path": plan["project_path"],
                "online": False,
                "rate_limited": False,
                "report": report,
                "text": rendered,
                "writes": False,
            }

        report = unified.analyze(
            home,
            project,
            task=task,
            online=True,
            categories=categories,
            profile=profile,
            agent=agent,
            transport=self._online_transport,
        )
        rendered = unified.render(report)
        warnings = [str(w) for w in report.get("warnings", [])]
        rate_limited = any("rate limit" in w.casefold() for w in warnings)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": plan["project_path"],
            "online": True,
            "rate_limited": rate_limited,
            "report": report,
            "text": rendered,
            "writes": False,
        }

    def _mcp_status(self, params: dict[str, Any]) -> dict[str, Any]:
        from owlog import mcp as mcp_mod

        _check_allowed_params(params, frozenset({"project_path", "agent"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        single_agent = _opt_str(params, "agent", max_len=32)
        if single_agent is not None:
            mcp_mod._agent(single_agent)
            agent_list = (single_agent,)
        else:
            agent_list = ("antigravity", "gemini", "codex", "claude", "grok", "codex-desktop")

        items = []
        for host in agent_list:
            row = mcp_mod.status(project, host)
            items.append(
                {
                    "agent": row["agent"],
                    "support": row["support"],
                    "source": sanitize_error_text(str(row["source"])),
                    "version_observed": row["version_observed"],
                    "project_path": row["project_path"],
                    "global_path": row["global_path"],
                    "project_servers": list(row["project_servers"]),
                    "global_servers": list(row["global_servers"]),
                    "notes": [sanitize_error_text(str(n)) for n in row["notes"]],
                }
            )
        return {
            "project_path": canonical_project_path(project),
            "agents": items,
            "network": "disabled",
            "writes": False,
            "executed": False,
            "credentials_exposed": False,
            "security_note": (
                "Read-only MCP inspection: server names only; environment values and credentials are never read or displayed. "
                "OwlogBrain never writes MCP configs or starts MCP servers."
            ),
        }

    def _inspect_mcp_plan(self, params: dict[str, Any]) -> tuple[Path, str, str, dict[str, Any]]:
        from owlog import mcp as mcp_mod

        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        identifier = mcp_mod._identifier(_req_str(params, "identifier", max_len=200))
        agent = _opt_str(params, "agent", max_len=32) or "antigravity"
        mcp_mod._agent(agent)

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "identifier": identifier,
            "agent": agent,
            "host": mcp_mod.REGISTRY_HOST,
        }
        plan_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        payload = {
            "project_path": canonical_proj,
            "identifier": identifier,
            "agent": agent,
            "services": [
                {
                    "host": mcp_mod.REGISTRY_HOST,
                    "category": "mcp",
                    "purpose": f"Read-only official MCP Registry /v0.1 metadata lookup for '{identifier}'",
                    "transmitted_terms": [identifier],
                }
            ],
            "never_transmitted": [
                "Raw project files or source code",
                "Local MCP configuration files or credentials",
                "Project or global memory notes",
                "Private local paths",
            ],
            "plan_digest": plan_digest,
            "writes": False,
            "executed": False,
            "network": "disabled",
        }
        return project, identifier, agent, payload

    def _mcp_inspect_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "identifier", "agent"}))
        _, _, _, payload = self._inspect_mcp_plan(params)
        return payload

    def _mcp_inspect_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_online:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Online MCP metadata lookup is disabled in offline-only mode.")
        from owlog import mcp as mcp_mod

        _check_allowed_params(params, frozenset({"project_path", "identifier", "agent", "expected_plan_digest"}))
        expected_digest = _req_str(params, "expected_plan_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_plan_digest' must be a 64-char hex digest.")
        preview_params = {k: v for k, v in params.items() if k != "expected_plan_digest"}
        project, identifier, agent, plan = self._inspect_mcp_plan(preview_params)
        if plan["plan_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "MCP inspection parameters changed since consent preview.",
                {"category": "stale_preview"},
            )
        base_getter = self._online_transport or mcp_mod._registry_get
        cached: dict[str, tuple[int, dict[str, str], bytes]] = {}

        def _single_get(url: str) -> tuple[int, dict[str, str], bytes]:
            if url not in cached:
                cached[url] = base_getter(url)
            return cached[url]

        inspected = mcp_mod.inspect_server(identifier, online=True, transport=_single_get)
        proposal = mcp_mod.diff(project, agent, identifier, online=True, transport=_single_get)
        errors = [sanitize_error_text(str(e)) for e in inspected.get("errors", [])]
        rate_limited = any("429" in e or "rate limit" in e.casefold() for e in errors)
        return {
            "project_path": plan["project_path"],
            "identifier": identifier,
            "agent": agent,
            "found": bool(inspected.get("found")),
            "record": inspected.get("record"),
            "diff": proposal,
            "errors": errors,
            "rate_limited": rate_limited,
            "writes": False,
            "executed": False,
            "network": "enabled",
        }

    def _inspect_repos_plan(self, params: dict[str, Any]) -> tuple[list[str], bool, dict[str, Any]]:
        from owlog import repos as repos_mod

        raw_ids = params.get("identifiers")
        if not isinstance(raw_ids, list) or not all(isinstance(x, str) for x in raw_ids):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'identifiers' must be an array of owner/repo strings.")
        compare = _opt_bool(params, "compare", default=len(raw_ids) > 1)
        count = len(raw_ids)
        if (compare and not 2 <= count <= 4) or (not compare and count != 1):
            raise OwlogError(Exit.USAGE, "Inspect takes one public repository. Compare takes two to four.")
        cleaned = [repos_mod._identity(item.strip()) for item in raw_ids]
        if not all(cleaned) or len(set(c.casefold() for c in cleaned if c)) != count:
            raise OwlogError(Exit.USAGE, "Provide distinct public GitHub repository identifiers as owner/repository.")
        identifiers = [str(c) for c in cleaned]
        digest_input = {
            "identifiers": identifiers,
            "compare": compare,
            "host": "api.github.com",
        }
        plan_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        payload = {
            "identifiers": identifiers,
            "compare": compare,
            "services": [
                {
                    "host": "api.github.com",
                    "category": "repos",
                    "purpose": (
                        f"Read-only public GitHub metadata comparison for {', '.join(identifiers)}"
                        if compare
                        else f"Read-only public GitHub metadata inspection for {identifiers[0]}"
                    ),
                    "transmitted_terms": identifiers,
                }
            ],
            "never_transmitted": [
                "Raw project files or source code",
                "Project or global memory notes",
                "Private local paths or credentials",
            ],
            "plan_digest": plan_digest,
            "writes": False,
            "executed": False,
            "network": "disabled",
        }
        return identifiers, compare, payload

    def _repos_inspect_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"identifiers", "compare"}))
        _, _, payload = self._inspect_repos_plan(params)
        return payload

    def _repos_inspect_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_online:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Online repository inspection is disabled in offline-only mode.")
        from owlog import repos as repos_mod

        _check_allowed_params(params, frozenset({"identifiers", "compare", "expected_plan_digest"}))
        expected_digest = _req_str(params, "expected_plan_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_plan_digest' must be a 64-char hex digest.")
        preview_params = {k: v for k, v in params.items() if k != "expected_plan_digest"}
        identifiers, compare, plan = self._inspect_repos_plan(preview_params)
        if plan["plan_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "Repository inspection parameters changed since consent preview.",
                {"category": "stale_preview"},
            )
        repo_transport = (
            (lambda url, **_kw: self._online_transport(url))
            if self._online_transport is not None
            else None
        )
        report = repos_mod.inspect(
            identifiers,
            online=True,
            compare=compare,
            transport=repo_transport,
        )
        rendered = repos_mod.render(report, as_json=False)
        warnings = [sanitize_error_text(str(w)) for w in report.get("warnings", [])]
        stopped = str(report.get("stopped") or "")
        rate_limited = "rate limit" in stopped.casefold() or any("rate limit" in w.casefold() for w in warnings)
        return {
            "identifiers": identifiers,
            "compare": compare,
            "report": report,
            "text": rendered,
            "rate_limited": rate_limited,
            "writes": False,
            "executed": False,
            "network": "enabled",
        }

    # --- Phase 11.5.5: Secure Skill Lifecycle RPCs ---

    @staticmethod
    def _skill_adapter_note(agent: str) -> str:
        if agent == "antigravity":
            return "Shared .agents/skills destination (with Codex CLI). Antigravity CLI is live-verified on macOS only; IDE extensions and Windows remain pending."
        if agent == "codex":
            return "Shared .agents/skills destination (with Google Antigravity). Project-local skill folder only."
        if agent == "gemini":
            return "Supported project-local .gemini/skills destination. Gemini CLI live session verification remains pending."
        if agent == "claude":
            return "Supported project-local .claude/skills destination."
        if agent == "grok":
            return "Supported project-local .grok/skills destination."
        return "Unsupported skill installation destination."

    def _skills_list(self, params: dict[str, Any]) -> dict[str, Any]:
        from owlog import install as install_mod

        _check_allowed_params(params, frozenset({"project_path", "home"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        reg = load_bound_project(home, project)
        if reg is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = reg.project_id

        listed = install_mod.list_installed(home, project)
        verified = install_mod.verify(home, project)
        match_by_dest = {row["destination"]: bool(row["match"]) for row in verified["results"]}

        installed_items: list[dict[str, Any]] = []
        for entry in listed["skills"]:
            dest = str(entry["destination"])
            owners = list(install_mod._entry_owners(entry))
            parent_rel = str(Path(dest).parent.as_posix())
            shared_hosts = list(install_mod.SHARED_DESTINATIONS.get(parent_rel, ()))
            intact = match_by_dest.get(dest, False)
            installed_items.append(
                {
                    "name": entry.get("name", Path(dest).name),
                    "repository": entry.get("repository", ""),
                    "commit_sha": entry.get("commit_sha", ""),
                    "skill_path": entry.get("skill_path", "SKILL.md"),
                    "digest": entry.get("digest", ""),
                    "previous_digest": entry.get("previous_digest") or None,
                    "destination": dest,
                    "owners": owners,
                    "shared_destination": len(shared_hosts) > 1,
                    "shared_hosts": shared_hosts,
                    "installed_at": entry.get("installed_at", ""),
                    "license_name": entry.get("license_name", "unknown"),
                    "license_status": entry.get("license_status", "unknown"),
                    "security": entry.get("security", "unknown"),
                    "integrity_match": intact,
                    "integrity_status": "verified" if intact else "modified_or_missing",
                    "rollback_allowed": intact and len(owners) == 1,
                    "file_count": len(entry.get("files", [])),
                }
            )
        installed_items.sort(key=lambda r: (r["name"].casefold(), r["destination"]))

        # Also list existing quarantined candidates under OWLOG_HOME/quarantine/<project_id>/
        quarantined_items: list[dict[str, Any]] = []
        q_root = home / "quarantine" / project_id
        if q_root.is_dir() and not is_link_or_reparse(q_root):
            refuse_symlinks_under_home(home, q_root)
            for child in sorted(q_root.iterdir(), key=lambda p: p.name):
                if not child.is_dir() or is_link_or_reparse(child) or child.name.startswith("."):
                    continue
                if not _SHA256_HEX.fullmatch(child.name):
                    continue
                try:
                    manifest = install_mod._load_manifest(home, project_id, child.name)
                    quarantined_items.append(
                        {
                            "digest": manifest["digest"],
                            "name": manifest["name"],
                            "repository": manifest["repository"],
                            "commit_sha": manifest["commit_sha"],
                            "skill_path": manifest["skill_path"],
                            "license_name": manifest["license_name"],
                            "license_status": manifest["license_status"],
                            "security": manifest["security"],
                            "findings": list(manifest["findings"]),
                            "self_contained": bool(manifest["self_contained"]),
                            "install_allowed": bool(manifest["install_allowed"]),
                            "file_count": len(manifest["files"]),
                            "tampered": False,
                            "error": "",
                        }
                    )
                except OwlogError as exc:
                    quarantined_items.append(
                        {
                            "digest": child.name,
                            "name": child.name[:12],
                            "repository": "",
                            "commit_sha": "",
                            "skill_path": "",
                            "license_name": "unknown",
                            "license_status": "unknown",
                            "security": "blocked",
                            "findings": ["manifest-integrity-error"],
                            "self_contained": False,
                            "install_allowed": False,
                            "file_count": 0,
                            "tampered": True,
                            "error": sanitize_error_text(exc.message),
                        }
                    )

        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": canonical_project_path(project),
            "project_id": project_id,
            "installed": installed_items,
            "quarantined": quarantined_items,
            "supported_agents": list(install_mod.DESTINATIONS.keys()),
            "note": listed["note"],
            "writes": False,
            "network": "disabled",
        }

    def _skills_verify(self, params: dict[str, Any]) -> dict[str, Any]:
        from owlog import install as install_mod

        _check_allowed_params(params, frozenset({"project_path", "home"}))
        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists() or load_bound_project(home, project) is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        res = install_mod.verify(home, project)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": canonical_project_path(project),
            "results": res["results"],
            "all_verified": all(bool(r["match"]) for r in res["results"]),
            "writes": False,
            "network": "disabled",
        }

    def _inspect_skill_quarantine_plan(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, str, str, str, dict[str, Any]]:
        from owlog import install as install_mod

        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        reg = load_bound_project(home, project)
        if reg is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = reg.project_id

        raw_repo = _req_str(params, "repository", max_len=120).strip()
        owner, repo = install_mod._repository(raw_repo)
        repository = f"{owner}/{repo}"
        commit_sha = _req_str(params, "commit_sha", max_len=64).strip().lower()
        if not install_mod._is_sha(commit_sha):
            raise OwlogError(Exit.USAGE, "Commit SHA must be 40 hexadecimal characters.")
        skill_path = _req_str(params, "skill_path", max_len=240).strip()
        if not install_mod._safe_skill_path(skill_path) or Path(skill_path).name != "SKILL.md":
            raise OwlogError(Exit.PATH, "Skill path must be a relative SKILL.md path.")

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "repository": repository,
            "commit_sha": commit_sha,
            "skill_path": skill_path,
        }
        plan_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "home": str(home),
            "home_source": home_source,
            "repository": repository,
            "commit_sha": commit_sha,
            "skill_path": skill_path,
            "services": [
                {
                    "host": "api.github.com",
                    "category": "skills",
                    "purpose": f"Read pinned commit & tree metadata for {repository}@{commit_sha[:12]}",
                    "transmitted_terms": [repository, commit_sha],
                },
                {
                    "host": "raw.githubusercontent.com",
                    "category": "skills",
                    "purpose": f"Download bounded pinned files under {skill_path} into private quarantine (never executed)",
                    "transmitted_terms": [repository, commit_sha, skill_path],
                },
            ],
            "never_transmitted": [
                "Raw project files or source code",
                "Project or global memory notes",
                "Checkpoints and session history",
                "Private local paths or credentials",
            ],
            "limits": {
                "max_files": install_mod.MAX_FILES,
                "max_file_bytes": install_mod.MAX_FILE_BYTES,
                "max_total_bytes": install_mod.MAX_TOTAL_BYTES,
                "max_depth": install_mod.MAX_DEPTH,
                "max_requests": install_mod.MAX_REQUESTS,
                "max_seconds": install_mod.MAX_SECONDS,
            },
            "plan_digest": plan_digest,
            "writes": False,
            "network": "disabled",
        }
        return project, home, home_source, project_id, repository, commit_sha, skill_path, payload

    def _skills_quarantine_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "repository", "commit_sha", "skill_path", "home"}))
        _, _, _, _, _, _, _, payload = self._inspect_skill_quarantine_plan(params)
        return payload

    def _skills_quarantine_execute(self, params: dict[str, Any]) -> dict[str, Any]:
        if not (self.allow_online and self.allow_writes):
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Skill quarantine download requires consented online and approved write modes.")
        from owlog import install as install_mod

        _check_allowed_params(
            params,
            frozenset({"project_path", "repository", "commit_sha", "skill_path", "home", "expected_plan_digest"}),
        )
        expected_digest = _req_str(params, "expected_plan_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_plan_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_plan_digest"}
        project, home, home_source, project_id, repository, commit_sha, skill_path, plan = (
            self._inspect_skill_quarantine_plan(preview_params)
        )
        if plan["plan_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "Quarantine download parameters changed since consent preview.",
                {"category": "stale_preview"},
            )

        q_transport = (
            (lambda url, **_kw: self._online_transport(url))
            if self._online_transport is not None
            else None
        )
        staged = install_mod.quarantine(
            home,
            project,
            repository=repository,
            commit_sha=commit_sha,
            skill_path=skill_path,
            transport=q_transport,
        )
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": plan["project_path"],
            "project_id": project_id,
            "digest": staged["digest"],
            "name": staged["name"],
            "repository": staged["repository"],
            "commit_sha": staged["commit_sha"],
            "skill_path": staged["skill_path"],
            "license_name": staged["license_name"],
            "license_status": staged["license_status"],
            "security": staged["security"],
            "findings": list(staged["findings"]),
            "self_contained": bool(staged["self_contained"]),
            "install_allowed": bool(staged["install_allowed"]),
            "file_count": int(staged["file_count"]),
            "requests": int(staged.get("requests", 0)),
            "writes": True,
            "network": "enabled",
        }

    def _inspect_skill_candidate(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, str, str, dict[str, Any]]:
        from owlog import install as install_mod

        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        reg = load_bound_project(home, project)
        if reg is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = reg.project_id

        digest = _req_str(params, "digest", max_len=64).strip().lower()
        if not _SHA256_HEX.fullmatch(digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'digest' must be a 64-char SHA-256 hex string.")
        agent = _opt_str(params, "agent", max_len=32, allow_empty=True) or ""
        if agent and agent not in install_mod.DESTINATIONS:
            raise OwlogError(
                Exit.USAGE,
                "Unsupported skill target assistant. Choose antigravity, codex, claude, grok, or gemini.",
            )

        manifest = install_mod._load_manifest(home, project_id, digest)
        preview_rep = install_mod.preview(home, project, digest=digest, agent=agent)
        q_dir = install_mod._quarantine_dir(home, project_id, digest)

        # Build inert plain-text file previews (bounded, never executed or rendered as HTML)
        file_rows: list[dict[str, Any]] = []
        for item in manifest["files"]:
            rel = str(item["path"])
            fpath = q_dir / rel
            excerpt = ""
            try:
                raw_text = fpath.read_text(encoding="utf-8")
                safe_text = sanitize_error_text(raw_text)
                excerpt = safe_text[:4000] + ("\n... [truncated for preview]" if len(safe_text) > 4000 else "")
            except (OSError, UnicodeError):
                excerpt = "[unreadable text]"
            file_rows.append(
                {
                    "path": rel,
                    "sha256": item["sha256"],
                    "bytes": int(item["bytes"]),
                    "executable": bool(item.get("executable")),
                    "excerpt": excerpt,
                }
            )

        passed_checks = [
            f"Pinned commit verified ({manifest['commit_sha'][:12]})",
            f"SHA-256 manifest verified across {len(manifest['files'])} file(s)",
            "Bounded file count, size, and directory depth checks passed",
            "No symlinks, submodules, path traversal, or case collisions",
        ]
        warnings: list[str] = []
        rejected_reasons: list[str] = []
        unknown_items = [
            "Static inspection is not a guarantee of complete safety; review the inert text before approving.",
            "License detection is automated metadata analysis, not legal advice.",
            "Installing a project skill does not prove an assistant has loaded it in a live session.",
        ]

        if manifest["license_status"] == "known-permissive":
            passed_checks.append(f"Permissive license marker detected ({manifest['license_name']})")
        else:
            rejected_reasons.append(
                f"License check failed ({manifest['license_status']}: {manifest['license_name']})."
            )

        if manifest["security"] == "no-known-blocker":
            passed_checks.append("No blocked prompt-injection, credential, or destructive patterns detected")
        elif manifest["security"] == "review":
            warnings.append("Static scan flagged patterns requiring human review before approval.")
        else:
            rejected_reasons.append(f"Static security check rejected this candidate ({manifest['security']}).")

        if manifest["self_contained"]:
            passed_checks.append("Skill directory is self-contained (no external relative references)")
        else:
            rejected_reasons.append("Skill references external files or undeclared dependencies outside its folder.")

        for finding in manifest["findings"]:
            if finding in {"unsupported-file", "external-reference"} or manifest["security"] == "blocked":
                if finding not in rejected_reasons:
                    rejected_reasons.append(f"Finding: {finding}")
            else:
                warnings.append(f"Review finding: {finding}")

        # Shared ownership & destination state assessment
        target_dest = f"{install_mod.DESTINATIONS[agent]}/{manifest['name']}" if agent else ""
        parent_rel = install_mod.DESTINATIONS[agent] if agent else ""
        shared_hosts = list(install_mod.SHARED_DESTINATIONS.get(parent_rel, ())) if parent_rel else []
        inventory = install_mod._read_inventory(home, project_id)
        managed = install_mod._managed_entry(inventory, target_dest) if target_dest else None
        existing_owners = list(install_mod._entry_owners(managed)) if managed is not None else []
        existing_digest = str(managed.get("digest", "")) if managed is not None else ""
        dest_abs = (project / target_dest) if target_dest else None

        same_digest_attach = False
        conflicting_owner_block = False
        unmanaged_conflict = False
        modified_install_block = False
        dest_state = "absent"
        shared_warning = ""
        blocking_reason = ""

        if agent and dest_abs is not None:
            if managed is not None:
                intact = dest_abs.exists() and install_mod._matches_entry(dest_abs, managed)
                other_owners = [o for o in existing_owners if o != agent]
                if not intact:
                    dest_state = "modified"
                    modified_install_block = True
                    blocking_reason = "Existing installed skill files were modified on disk. Owlog preserved them and refused to overwrite."
                elif existing_digest == digest:
                    dest_state = "same_digest"
                    same_digest_attach = agent not in existing_owners
                    if other_owners:
                        names = ", ".join(_FRIENDLY_HOST_NAMES.get(o, o) for o in other_owners)
                        shared_warning = (
                            f"{target_dest} is already installed at this exact revision for {names}. "
                            f"Approving attaches {_FRIENDLY_HOST_NAMES.get(agent, agent)} as a co-owner without rewriting files."
                        )
                elif other_owners:
                    dest_state = "conflicting_owner_revision"
                    conflicting_owner_block = True
                    names = ", ".join(_FRIENDLY_HOST_NAMES.get(o, o) for o in other_owners)
                    blocking_reason = (
                        f"Shared destination {target_dest} is installed at a different revision for {names}. "
                        "Detach the other assistant first before replacing it."
                    )
                else:
                    dest_state = "update_single_owner"
            elif dest_abs.exists():
                dest_state = "unmanaged_exists"
                unmanaged_conflict = True
                blocking_reason = f"Destination {target_dest} already exists and is not managed by OwlogBrain. Refusing to overwrite."
            else:
                dest_state = "absent"
                if len(shared_hosts) > 1:
                    other = [h for h in shared_hosts if h != agent]
                    names = ", ".join(_FRIENDLY_HOST_NAMES.get(o, o) for o in other)
                    shared_warning = (
                        f"{parent_rel} is shared with {names}. Owlog tracks ownership per assistant so removing one will not silently remove another's ownership."
                    )

        if not manifest["install_allowed"] and not blocking_reason:
            blocking_reason = "This quarantined skill did not pass automatic installation safety and license checks."
        if not agent and not blocking_reason:
            blocking_reason = "Select a supported assistant destination before approving installation."

        can_approve = bool(
            agent
            and manifest["install_allowed"] is True
            and not conflicting_owner_block
            and not unmanaged_conflict
            and not modified_install_block
        )

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "agent": agent,
            "repository": manifest["repository"],
            "commit_sha": manifest["commit_sha"],
            "skill_path": manifest["skill_path"],
            "name": manifest["name"],
            "digest": manifest["digest"],
            "destination": target_dest,
            "license_status": manifest["license_status"],
            "security": manifest["security"],
            "findings": list(manifest["findings"]),
            "existing_owners": existing_owners,
            "existing_digest": existing_digest,
            "dest_state": dest_state,
        }
        approval_preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload = {
            "home": str(home),
            "home_source": home_source,
            "project_path": canonical_proj,
            "project_id": project_id,
            "digest": manifest["digest"],
            "name": manifest["name"],
            "repository": manifest["repository"],
            "commit_sha": manifest["commit_sha"],
            "tree_sha": manifest["tree_sha"],
            "skill_path": manifest["skill_path"],
            "target_agent": agent,
            "target_destination": target_dest,
            "adapter_note": self._skill_adapter_note(agent) if agent else "",
            "license_name": manifest["license_name"],
            "license_status": manifest["license_status"],
            "security": manifest["security"],
            "findings": list(manifest["findings"]),
            "self_contained": bool(manifest["self_contained"]),
            "install_allowed": bool(manifest["install_allowed"]),
            "passed_checks": passed_checks,
            "warnings": warnings,
            "rejected_reasons": rejected_reasons,
            "unknown_items": unknown_items,
            "files": file_rows,
            "shared_impact": {
                "is_shared_destination": len(shared_hosts) > 1,
                "shared_hosts": shared_hosts,
                "existing_owners": existing_owners,
                "existing_digest": existing_digest,
                "same_digest_attach": same_digest_attach,
                "conflicting_owner_block": conflicting_owner_block,
                "warning": shared_warning,
            },
            "destination_state": dest_state,
            "can_approve_and_install": can_approve,
            "blocking_reason": blocking_reason,
            "approval_preview_digest": approval_preview_digest,
            "inspection_disclaimer": preview_rep.get("inspection", "static text scan, not a safety guarantee"),
            "writes": False,
            "network": "disabled",
        }
        return project, home, home_source, project_id, digest, agent, payload

    def _skills_inspect(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "digest", "agent", "home"}))
        _, _, _, _, _, _, payload = self._inspect_skill_candidate(params)
        return payload

    def _skills_install_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        from owlog import install as install_mod

        _check_allowed_params(
            params,
            frozenset({"project_path", "digest", "agent", "home", "expected_preview_digest"}),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")
        agent = _req_str(params, "agent", max_len=32).strip()
        if agent not in install_mod.DESTINATIONS:
            raise OwlogError(
                Exit.USAGE,
                "Unsupported skill target assistant. Choose antigravity, codex, claude, grok, or gemini.",
            )

        preview_params = {k: v for k, v in params.items() if k != "expected_preview_digest"}
        project, home, home_source, project_id, digest, _, inspected = self._inspect_skill_candidate(preview_params)
        if inspected["approval_preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "Quarantined content or installation destination changed since review. Please re-inspect before approving.",
                {"category": "stale_preview"},
            )
        if not inspected["can_approve_and_install"]:
            raise OwlogError(
                Exit.PATH,
                inspected["blocking_reason"] or "This skill cannot be installed in its current state.",
            )

        # Record explicit approval bound to digest/agent if not already recorded, then install atomically.
        approval_file = install_mod._approval_path(home, project_id, digest, agent)
        if not approval_file.exists():
            install_mod.approve(home, project, digest=digest, agent=agent, decision="explicit")
        installed = install_mod.install(home, project, digest=digest, agent=agent)
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": inspected["project_path"],
            "project_id": project_id,
            "action": installed["action"],
            "digest": installed["digest"],
            "destination": installed["destination"],
            "owners": list(installed["owners"]),
            "verified": bool(installed["verified"]),
            "writes": installed["action"] != "unchanged",
        }

    def _inspect_skill_manage(
        self,
        params: dict[str, Any],
    ) -> tuple[Path, Path, str, str, str, str, str, dict[str, Any]]:
        from owlog import install as install_mod

        project = _resolve_project_dir(_req_str(params, "project_path"))
        assert project is not None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        reg = load_bound_project(home, project)
        if reg is None:
            raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
        project_id = reg.project_id

        destination = _req_str(params, "destination", max_len=240).strip()
        operation = _req_str(params, "operation", max_len=16).strip()
        if operation not in {"rollback", "remove"}:
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'operation' must be rollback or remove.")
        agent = _opt_str(params, "agent", max_len=32, allow_empty=True) or ""
        if agent and agent not in install_mod.DESTINATIONS:
            raise OwlogError(Exit.USAGE, "Assistant must be codex, claude, grok, antigravity, or gemini.")

        inventory = install_mod._read_inventory(home, project_id)
        entry = install_mod._managed_entry(inventory, destination)
        if entry is None:
            raise OwlogError(Exit.PATH, "That destination is not an Owlog-managed skill.")

        owners = list(install_mod._entry_owners(entry))
        current_path = project / destination
        install_mod._inside(project, current_path)
        intact = (not current_path.exists()) or install_mod._matches_entry(current_path, entry)
        previous_digest = entry.get("previous_digest") or ""

        can_apply = False
        blocking_reason = ""
        planned_action = "blocked"
        remaining_owners: list[str] = []

        if not intact:
            blocking_reason = "Installed skill files were modified outside OwlogBrain. They will be left in place."
        elif operation == "rollback":
            if len(owners) > 1:
                names = ", ".join(_FRIENDLY_HOST_NAMES.get(o, o) for o in owners)
                blocking_reason = (
                    f"Shared skill destination is owned by multiple assistants ({names}). "
                    "Detach other owners first before rolling back."
                )
            else:
                planned_action = "restore_revision" if previous_digest else "remove_on_rollback"
                can_apply = True
        else:  # remove
            if len(owners) > 1 and not agent:
                names = ", ".join(_FRIENDLY_HOST_NAMES.get(o, o) for o in owners)
                blocking_reason = (
                    f"Shared skill destination is owned by multiple assistants ({names}). "
                    "Select one assistant to detach without affecting the other."
                )
            elif agent and agent not in owners:
                blocking_reason = f"Assistant '{agent}' does not own {destination}."
            else:
                remaining_owners = [o for o in owners if o != agent] if agent else []
                planned_action = "detach_owner" if remaining_owners else "remove_files"
                can_apply = True

        canonical_proj = canonical_project_path(project)
        digest_input = {
            "project_path": canonical_proj,
            "project_id": project_id,
            "destination": destination,
            "operation": operation,
            "agent": agent,
            "entry_digest": entry.get("digest", ""),
            "previous_digest": previous_digest,
            "owners": owners,
            "intact": intact,
            "planned_action": planned_action,
        }
        preview_digest = hashlib.sha256(
            json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        payload = {
            "home": str(home),
            "home_source": home_source,
            "project_path": canonical_proj,
            "project_id": project_id,
            "name": entry.get("name", Path(destination).name),
            "destination": destination,
            "operation": operation,
            "agent": agent,
            "owners": owners,
            "remaining_owners": remaining_owners,
            "current_digest": entry.get("digest", ""),
            "previous_digest": previous_digest or None,
            "integrity_match": intact,
            "planned_action": planned_action,
            "can_apply": can_apply,
            "blocking_reason": blocking_reason,
            "preview_digest": preview_digest,
            "writes": False,
        }
        return project, home, home_source, project_id, destination, operation, agent, payload

    def _skills_manage_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(params, frozenset({"project_path", "destination", "operation", "agent", "home"}))
        _, _, _, _, _, _, _, payload = self._inspect_skill_manage(params)
        return payload

    def _skills_manage_apply(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_writes:
            raise _RpcError(ERR_METHOD_NOT_FOUND, "Write methods are disabled in read-only mode.")
        from owlog import install as install_mod

        _check_allowed_params(
            params,
            frozenset({"project_path", "destination", "operation", "agent", "home", "expected_preview_digest"}),
        )
        expected_digest = _req_str(params, "expected_preview_digest", max_len=64)
        if not _SHA256_HEX.fullmatch(expected_digest):
            raise _RpcError(ERR_INVALID_PARAMS, "Parameter 'expected_preview_digest' must be a 64-char hex digest.")

        preview_params = {k: v for k, v in params.items() if k != "expected_preview_digest"}
        project, home, home_source, project_id, destination, operation, agent, preview = (
            self._inspect_skill_manage(preview_params)
        )
        if preview["preview_digest"] != expected_digest:
            raise _RpcError(
                ERR_STALE_PREVIEW,
                "Installed skill state changed since preview. Please review a fresh preview.",
                {"category": "stale_preview"},
            )
        if not preview["can_apply"]:
            raise OwlogError(
                Exit.PATH,
                preview["blocking_reason"] or "This skill operation cannot be applied in its current state.",
            )

        if operation == "rollback":
            res = install_mod.rollback(home, project, destination=destination)
        else:
            res = install_mod.remove(home, project, destination=destination, agent=agent)

        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": preview["project_path"],
            "project_id": project_id,
            "action": res["action"],
            "destination": res["destination"],
            "restored": res.get("restored"),
            "removed_agent": res.get("removed_agent"),
            "remaining_owners": res.get("remaining_owners", []),
            "writes": True,
        }


def serve_streams(
    input_stream: BinaryIO,
    output_stream: BinaryIO,
    *,
    allow_writes: bool = False,
    allow_online: bool = False,
) -> int:
    """Serve framed JSON-RPC 2.0 requests sequentially over binary streams."""
    server = RpcServer(allow_writes=allow_writes, allow_online=allow_online)
    while not server.shutdown_requested:
        try:
            raw_body = read_frame(input_stream)
        except _FrameError as exc:
            error_msg = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": exc.code,
                    "message": sanitize_error_text(exc.message),
                    "data": {"category": "framing"},
                },
            }
            output_stream.write(encode_frame(error_msg))
            output_stream.flush()
            if exc.fatal:
                return Exit.USAGE
            continue

        if raw_body is None:
            return Exit.OK

        response = server.handle_message(raw_body)
        if response is not None:
            output_stream.write(encode_frame(response))
            output_stream.flush()
    return Exit.OK


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    allowed_flags = {"--allow-approved-writes", "--allow-consented-online"}
    if any(a not in allowed_flags for a in args) or len(args) != len(set(args)):
        sys.stderr.write(
            "owlog.rpc accepts no command-line arguments except --allow-approved-writes and --allow-consented-online.\n"
        )
        return Exit.USAGE
    allow_writes = "--allow-approved-writes" in args
    allow_online = "--allow-consented-online" in args

    # Own fd 1 exclusively for binary JSON-RPC framing; redirect sys.stdout to stderr.
    proto_fd = os.dup(sys.stdout.fileno())
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    if sys.platform == "win32":
        import msvcrt  # pragma: no cover - Windows binary pipe mode

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(proto_fd, os.O_BINARY)
    with os.fdopen(proto_fd, "wb", buffering=0) as proto_out:
        return serve_streams(
            sys.stdin.buffer,
            proto_out,
            allow_writes=allow_writes,
            allow_online=allow_online,
        )


if __name__ == "__main__":
    raise SystemExit(main())
