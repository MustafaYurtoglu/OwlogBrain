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
from owlog.paths import (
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
    MAX_QUERY_CHARS,
    SECRET_MESSAGE,
    looks_like_credential,
    refuse_overlapping_home,
    require_project_id,
    resolve_directory,
    resolve_home,
)
from owlog.status import render as render_status
from owlog.store import ensure_home, read_memory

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
    "memory.list",
    "memory.recall",
    "checkpoint.list",
    "checkpoint.latest",
    "checkpoint.resume",
    "discover.offline",
)

_WRITE_METHODS: tuple[str, ...] = (
    "project.enroll.apply",
)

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

    def __init__(self, *, allow_writes: bool = False) -> None:
        self.allow_writes = bool(allow_writes)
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
            "memory.list": self._memory_list,
            "memory.recall": self._memory_recall,
            "checkpoint.list": self._checkpoint_list,
            "checkpoint.latest": self._checkpoint_latest,
            "checkpoint.resume": self._checkpoint_resume,
            "discover.offline": self._discover_offline,
        }
        if self.allow_writes:
            self._handlers["project.enroll.apply"] = self._project_enroll_apply

    def _active_methods(self) -> list[str]:
        if self.allow_writes:
            return [*_ALLOWED_METHODS, *_WRITE_METHODS]
        return list(_ALLOWED_METHODS)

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
            "offline_only": True,
            "writes": self.allow_writes,
            "online_discovery": False,
            "skill_install": False,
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
        return {
            "home": str(home),
            "home_source": home_source,
            "project_path": str(project) if project is not None else None,
            "project_id": project_id,
            "agents": agents,
            "fields": fields,
            "text": text,
            "executed": False,
            "writes": False,
        }

    def _memory_list(self, params: dict[str, Any]) -> dict[str, Any]:
        _check_allowed_params(
            params,
            frozenset({"project_path", "home", "include_global", "include_observed", "limit"}),
        )
        raw_project = _opt_str(params, "project_path")
        include_global = _opt_bool(params, "include_global", default=False)
        include_observed = _opt_bool(params, "include_observed", default=True)
        limit = _opt_int(params, "limit", default=50, minimum=1, maximum=200)
        assert limit is not None

        project = _resolve_project_dir(raw_project) if raw_project is not None else None
        home, home_source = _resolve_read_home(_opt_str(params, "home"), project)
        if not home.exists():
            return {
                "home": str(home),
                "home_source": home_source,
                "project_id": None,
                "records": [],
                "counts": {"confirmed": 0, "observed": 0, "global": 0, "superseded": 0},
                "writes": False,
            }

        audited = confirmed_ids(home)
        project_id: str | None = None
        collected = []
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

        if include_global or project is None:
            gscan = read_memory(global_memory(home), "global", audited, home=home)
            counts["global"] = len(gscan.active) + (len(gscan.observed) if include_observed else 0)
            counts["superseded"] += len(gscan.superseded)
            collected.extend(gscan.active)
            if include_observed:
                collected.extend(gscan.observed)

        collected.sort(key=lambda rec: (rec.updated, rec.created, rec.id), reverse=True)
        records = [
            {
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
                "body": rec.body,
                "untrusted": True,
            }
            for rec in collected[:limit]
        ]
        return {
            "home": str(home),
            "home_source": home_source,
            "project_id": project_id,
            "records": records,
            "counts": counts,
            "writes": False,
        }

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


def serve_streams(
    input_stream: BinaryIO,
    output_stream: BinaryIO,
    *,
    allow_writes: bool = False,
) -> int:
    """Serve framed JSON-RPC 2.0 requests sequentially over binary streams."""
    server = RpcServer(allow_writes=allow_writes)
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
    allow_writes = False
    if args == ["--allow-approved-writes"]:
        allow_writes = True
    elif args:
        sys.stderr.write("owlog.rpc accepts no command-line arguments except --allow-approved-writes.\n")
        return Exit.USAGE

    # Own fd 1 exclusively for binary JSON-RPC framing; redirect sys.stdout to stderr.
    proto_fd = os.dup(sys.stdout.fileno())
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    if sys.platform == "win32":
        import msvcrt  # pragma: no cover - Windows binary pipe mode

        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(proto_fd, os.O_BINARY)
    with os.fdopen(proto_fd, "wb", buffering=0) as proto_out:
        return serve_streams(sys.stdin.buffer, proto_out, allow_writes=allow_writes)


if __name__ == "__main__":
    raise SystemExit(main())
