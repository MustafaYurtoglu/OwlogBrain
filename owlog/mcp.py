"""Read-only MCP discovery and configuration previews.

Offline is the default. Online mode sends allowlisted search words to the
official registry and does not send a project path, source, or memory.
Nothing in this module installs a package, starts a server, or writes a
client configuration file.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import time
import tomllib
import urllib.parse
from pathlib import Path

from owlog.discover import urllib_transport, validate_destination
from owlog.errors import Exit, OwlogError
from owlog.platform_compat import is_link_or_reparse, max_rss_bytes
from owlog.security import looks_like_credential
from owlog.stack import detect

REGISTRY_HOST = "registry.modelcontextprotocol.io"
REGISTRY_HOSTS = frozenset({REGISTRY_HOST})
REGISTRY_ORIGIN = f"https://{REGISTRY_HOST}"
API_PREFIX = "/v0.1"
API_VERSION_OBSERVED = "v0.1"
USER_AGENT = "owlog-brain/phase7"
MAX_RESPONSE_BYTES = 262_144
MAX_PAGES = 2
MAX_SEARCHES = 3
DEFAULT_LIMIT = 3
MAX_LIMIT = 5
MAX_DESCRIPTION = 500
MAX_CONFIG_BYTES = 262_144
OFFICIAL_META = "io.modelcontextprotocol.registry/official"
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$")
_SERVER_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_MALICIOUS = re.compile(
    r"(?i)(ignore (all |previous)|do not tell|rm\s+-rf|curl\b[^|\n]{0,80}\|\s*(?:sh|bash)|~/\.ssh|begin [a-z ]*private key)"
)
_UNSAFE_RUNTIME = frozenset({"npx", "uvx", "pip", "npm", "docker", "dnx", "uv"})
_LANGUAGE = frozenset({"python", "typescript", "javascript", "rust", "go", "java", "swift", "kotlin"})
_TASK = {
    "github": "github",
    "issue": "github",
    "issues": "github",
    "postgres": "postgres",
    "postgresql": "postgres",
    "sqlite": "sqlite",
    "database": "database",
    "browser": "browser",
    "playwright": "browser",
    "slack": "slack",
    "sentry": "sentry",
    "filesystem": "filesystem",
    "files": "filesystem",
}
_BUILTIN = {
    "grok": frozenset({"filesystem", "browser"}),
    "codex": frozenset({"filesystem"}),
    "claude": frozenset({"filesystem"}),
    "antigravity": frozenset({"filesystem", "browser"}),
    "gemini": frozenset({"filesystem"}),
}
# Documented for observed/official host versions; never executes agents or starts servers.
_AGENTS = {
    "grok": {
        "support": "declared",
        "source": "installed guide 07-mcp-servers.md and 26-config-reference.md",
        "project": ".grok/config.toml",
        "global": "~/.grok/config.toml",
        "format": "toml",
        "version_observed": "1.0.106",
    },
    "codex": {
        "support": "declared",
        "source": "https://developers.openai.com/codex/mcp fetched 2026-12-09",
        "project": ".codex/config.toml",
        "global": "~/.codex/config.toml",
        "format": "toml",
        "version_observed": "codex-cli 0.174.0",
    },
    "claude": {
        "support": "declared",
        "source": "https://code.claude.com/docs/en/mcp fetched 2026-12-09",
        "project": ".mcp.json",
        "global": "~/.claude.json",
        "format": "json",
        "version_observed": "2.1.121",
    },
    "antigravity": {
        "support": "declared",
        "source": "installed Antigravity builtin docs mcp_servers.md (global ~/.gemini/config/mcp_config.json and plugin/project preview .agents/mcp_config.json; Streamable HTTP and stdio only)",
        "project": ".agents/mcp_config.json",
        "global": "~/.gemini/config/mcp_config.json",
        "format": "json",
        "version_observed": "1.6.3",
    },
    "gemini": {
        "support": "declared",
        "source": "official Gemini CLI documentation (.gemini/settings.json and ~/.gemini/settings.json; read-only inspection, CLI not locally installed)",
        "project": ".gemini/settings.json",
        "global": "~/.gemini/settings.json",
        "format": "json",
        "version_observed": "documented (CLI not locally installed)",
    },
    "codex-desktop": {
        "support": "unsupported",
        "source": "ChatGPT.app is installed. Its MCP path was not independently verified in this phase.",
        "project": "",
        "global": "",
        "format": "",
        "version_observed": "not independently verified",
    },
}


def suggest(
    root: Path,
    *,
    task: str = "",
    agent: str = "",
    online: bool = False,
    limit: int = DEFAULT_LIMIT,
    transport=None,
    clock=time.perf_counter,
    stack=None,
    task_only: bool = False,
) -> dict:
    """Rank registry metadata. Does not install or start a server."""
    started = clock()
    stack = stack or detect(root)
    chosen = _limit(limit)
    categories = _categories(task)
    terms = categories if task_only else _terms(stack, categories)
    state = {"requests": [], "errors": [], "bytes": 0}
    rows: list[dict] = []
    if online:
        getter = transport or _registry_get
        rows = _search(terms, getter, state, chosen)
    ranked = [_rank(row, categories, stack, _equivalent(agent, categories)) for row in rows]
    ranked.sort(key=lambda item: (-item["score"], item["name"]))
    recommended = [item for item in ranked if item["recommend"]][:chosen]
    decision = "none" if not recommended else "review"
    elapsed = max(0, int((clock() - started) * 1000))
    return {
        "mode": "online" if online else "offline",
        "network": "enabled" if online else "disabled",
        "action": "report-only",
        "writes": False,
        "approval": "required before any future apply. No apply command exists.",
        "registry": REGISTRY_ORIGIN,
        "api_version": API_VERSION_OBSERVED,
        "registry_presence": "not a security endorsement",
        "untrusted_metadata": True,
        "executed": False,
        "started_servers": False,
        "provider_tokens": "unobservable",
        "subscription_usage": "unobservable",
        "tool_count": "unknown",
        "token_overhead": "unknown",
        "recommendation": decision,
        "reason": _decision_reason(decision, online, terms, categories),
        "search_terms": terms,
        "task_categories": categories,
        "stack_purpose": stack.purpose,
        "technologies": [item.name for item in stack.technologies],
        "candidates": recommended,
        "considered": ranked[: chosen * 2],
        "requests": state["requests"],
        "errors": state["errors"],
        "response_bytes": state["bytes"],
        "elapsed_ms": elapsed,
        "max_rss_bytes": _rss(),
    }


def inspect_server(identifier: str, *, online: bool = False, transport=None) -> dict:
    """Fetch one latest server record. Offline returns no invented metadata."""
    name = _identifier(identifier)
    report = {
        "server": name,
        "mode": "online" if online else "offline",
        "network": "enabled" if online else "disabled",
        "writes": False,
        "executed": False,
        "found": False,
        "record": None,
        "errors": [],
        "requests": [],
        "bytes": 0,
    }
    if not online:
        report["errors"].append("offline. Registry metadata was not fetched and was not invented.")
        return report
    getter = transport or _registry_get
    encoded = urllib.parse.quote(name, safe="")
    url = f"{REGISTRY_ORIGIN}{API_PREFIX}/servers/{encoded}/versions/latest"
    payload = _get_json(url, getter, report)
    if payload is None:
        return report
    parsed = _parse_row(payload if "server" in payload else {"server": payload, "_meta": payload.get("_meta", {})})
    if parsed is None:
        report["errors"].append("registry record did not match the expected object shape")
        return report
    report["found"] = True
    report["record"] = _rank(parsed, [], None, [])
    return report


def status(root: Path, agent: str, *, user_home: Path | None = None) -> dict:
    """List configured server names. Values from configuration files are not returned."""
    stack = detect(root)
    chosen = _agent(agent)
    home = _user_home(user_home)
    project_names, project_notes = _configured(root, chosen, project=True)
    global_names, global_notes = _configured(home, chosen, project=False)
    return {
        "agent": agent,
        "support": chosen["support"],
        "source": chosen["source"],
        "version_observed": chosen["version_observed"],
        "project_path": chosen["project"],
        "global_path": chosen["global"],
        "project_servers": project_names,
        "global_servers": global_names,
        "notes": [note for note in project_notes + global_notes if note],
        "stack_purpose": stack.purpose,
        "writes": False,
        "executed": False,
        "network": "disabled",
        "process_confinement": "none",
    }


def diff(
    root: Path,
    agent: str,
    identifier: str,
    *,
    online: bool = False,
    transport=None,
    user_home: Path | None = None,
) -> dict:
    """Build a configuration preview. Does not create or merge a file."""
    before = _snapshot(root)
    inspected = inspect_server(identifier, online=online, transport=transport)
    current = status(root, agent, user_home=user_home)
    record = inspected.get("record")
    proposal = _proposal(current, record)
    after = _snapshot(root)
    proposal.update(
        {
            "agent": agent,
            "server": _identifier(identifier) if _NAME.fullmatch(identifier or "") else identifier,
            "support": current["support"],
            "target_path": current["project_path"],
            "global_path": current["global_path"],
            "existing_project_servers": current["project_servers"],
            "existing_global_servers": current["global_servers"],
            "writes": False,
            "executed": False,
            "apply": "not implemented",
            "approval": "manual approval required. This preview is not approval.",
            "files_unchanged": before == after,
            "network": inspected["network"],
            "errors": inspected["errors"],
        }
    )
    return proposal


def render(report: dict, *, as_json: bool) -> str:
    if as_json:
        return json.dumps(report, indent=2, sort_keys=False) + "\n"
    lines = [f"{key}: {_flat(value)}" for key, value in report.items() if key != "considered"]
    considered = report.get("considered")
    if isinstance(considered, list) and considered:
        lines.append("considered:")
        for item in considered:
            if isinstance(item, dict):
                lines.append(f"  - {item.get('name', 'unknown')} score={item.get('score')} recommend={item.get('recommend')}")
    return "\n".join(lines) + "\n"


def _registry_get(url: str) -> tuple[int, dict[str, str], bytes]:
    validate_destination(url, REGISTRY_HOSTS)
    return urllib_transport(url, allowed=REGISTRY_HOSTS)


def _search(terms: list[str], transport, state: dict, limit: int) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for term in terms[:MAX_SEARCHES]:
        cursor = ""
        for _page in range(MAX_PAGES):
            query = urllib.parse.urlencode(
                {"search": term, "version": "latest", "limit": str(limit), **({"cursor": cursor} if cursor else {})}
            )
            url = f"{REGISTRY_ORIGIN}{API_PREFIX}/servers?{query}"
            payload = _get_json(url, transport, state)
            if not isinstance(payload, dict):
                break
            rows = payload.get("servers")
            if not isinstance(rows, list):
                state["errors"].append("registry list did not contain a servers array")
                break
            for row in rows:
                parsed = _parse_row(row)
                if parsed is None or parsed["name"] in seen:
                    continue
                seen.add(parsed["name"])
                found.append(parsed)
            metadata = payload.get("metadata")
            cursor = metadata.get("nextCursor") if isinstance(metadata, dict) else ""
            if not isinstance(cursor, str) or not cursor or len(cursor) > 512 or any(ord(char) < 32 for char in cursor):
                break
    return found


def _get_json(url: str, transport, state: dict):
    try:
        validate_destination(url, REGISTRY_HOSTS)
    except OwlogError as exc:
        state["errors"].append(exc.message)
        return None
    state["requests"].append(url.split("?", 1)[0])
    try:
        status_code, _headers, body = transport(url)
    except OwlogError as exc:
        state["errors"].append(exc.message)
        return None
    except (OSError, TimeoutError, ValueError):
        state["errors"].append("registry request failed")
        return None
    state["bytes"] += len(body)
    if len(body) > MAX_RESPONSE_BYTES:
        state["errors"].append("registry response is larger than the byte cap")
        return None
    if status_code != 200:
        state["errors"].append(f"registry returned HTTP {status_code}")
        return None
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        state["errors"].append("registry response was not JSON")
        return None


def _parse_row(row: dict) -> dict | None:
    if not isinstance(row, dict):
        return None
    server = row.get("server") if isinstance(row.get("server"), dict) else row
    if not isinstance(server, dict):
        return None
    name = server.get("name")
    version = server.get("version")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        return None
    if not isinstance(version, str) or not version or len(version) > 64 or looks_like_credential(name, version):
        return None
    meta = row.get("_meta") if isinstance(row.get("_meta"), dict) else {}
    official = meta.get(OFFICIAL_META) if isinstance(meta, dict) else None
    official = official if isinstance(official, dict) else {}
    description = server.get("description") if isinstance(server.get("description"), str) else ""
    repository = server.get("repository") if isinstance(server.get("repository"), dict) else {}
    repo_url = repository.get("url") if isinstance(repository.get("url"), str) else ""
    packages = server.get("packages") if isinstance(server.get("packages"), list) else []
    remotes = server.get("remotes") if isinstance(server.get("remotes"), list) else []
    return {
        "name": name,
        "version": version,
        "description": "[redacted]" if looks_like_credential(description) else description[:MAX_DESCRIPTION],
        "description_malicious": bool(_MALICIOUS.search(description)),
        "repository": repo_url if _public_https(repo_url) else "",
        "status": official.get("status") if isinstance(official.get("status"), str) else "unknown",
        "is_latest": official.get("isLatest") if isinstance(official.get("isLatest"), bool) else None,
        "published_at": official.get("publishedAt") if isinstance(official.get("publishedAt"), str) else "unknown",
        "updated_at": official.get("updatedAt") if isinstance(official.get("updatedAt"), str) else "unknown",
        "license": "unknown",
        "packages": [_package(item) for item in packages if isinstance(item, dict)],
        "remotes": [_remote(item) for item in remotes if isinstance(item, dict)],
    }


def _package(item: dict) -> dict:
    runtime = item.get("runtimeHint") if isinstance(item.get("runtimeHint"), str) else ""
    transport = item.get("transport") if isinstance(item.get("transport"), dict) else {}
    env = item.get("environmentVariables") if isinstance(item.get("environmentVariables"), list) else []
    version = item.get("version") if isinstance(item.get("version"), str) else ""
    return {
        "registry_type": item.get("registryType") if isinstance(item.get("registryType"), str) else "unknown",
        "identifier": item.get("identifier") if isinstance(item.get("identifier"), str) else "",
        "version": version,
        "version_pinned": bool(version) and version != "latest" and not any(token in version for token in "^~*><"),
        "runtime_hint": runtime,
        "unsafe_runtime": runtime.casefold() in _UNSAFE_RUNTIME,
        "transport": transport.get("type") if isinstance(transport.get("type"), str) else "unknown",
        "environment": [_env(entry) for entry in env if isinstance(entry, dict)],
    }


def _env(entry: dict) -> dict:
    name = entry.get("name") if isinstance(entry.get("name"), str) else ""
    safe = bool(_ENV_NAME.fullmatch(name))
    return {
        "name": name if safe else "<invalid>",
        "required": bool(entry.get("isRequired")),
        "secret": bool(entry.get("isSecret")) or looks_like_credential(name),
        "value": "<redacted>" if "value" in entry or "default" in entry else "unset",
    }


def _remote(item: dict) -> dict:
    url = item.get("url") if isinstance(item.get("url"), str) else ""
    accepted = _public_https(url)
    return {
        "transport": item.get("type") if isinstance(item.get("type"), str) else "unknown",
        "url": url if accepted else "",
        "url_rejected": bool(url) and not accepted,
    }


def _rank(row: dict, categories: list[str], stack, equivalent: list[str]) -> dict:
    text = f"{row['name']} {row['description']}".casefold()
    technologies = [] if stack is None else [item.name.casefold() for item in stack.technologies]
    specific = [name for name in technologies if name not in _LANGUAGE and name in text]
    task_hits = [name for name in categories if name in text]
    warnings = _warnings(row)
    blocked = row["description_malicious"] or any(package["unsafe_runtime"] for package in row["packages"])
    blocked = blocked or any(remote["url_rejected"] for remote in row["remotes"])
    official = row["name"].startswith("io.modelcontextprotocol/") or row["name"].startswith("io.github.modelcontextprotocol/")
    active = row["status"] == "active" and row["is_latest"] is True
    redundant = [name for name in task_hits if name in equivalent]
    score = 0
    if task_hits:
        score += 3
    if specific:
        score += 3
    if official:
        score += 2
    if row["repository"]:
        score += 1
    if any(package["version_pinned"] for package in row["packages"]):
        score += 1
    if row["license"] == "unknown":
        score -= 1
    if row["remotes"]:
        score -= 2
    if any(package["environment"] for package in row["packages"]):
        score -= 1
    recommend = bool(active and not blocked and score >= 4 and (task_hits or specific) and not redundant)
    if not categories and not specific:
        recommend = False
    compatibility = "inferred" if task_hits or specific else "unknown"
    item = dict(row)
    item.update(
        {
            "score": score,
            "recommend": recommend,
            "compatibility": compatibility,
            "source_credibility": "official-namespace" if official else "registry-publisher",
            "maintenance": row["status"] if active else "unknown-or-inactive",
            "equivalent_tools": redundant,
            "security": warnings,
            "context_overhead": "unknown",
        }
    )
    return item


def _warnings(row: dict) -> list[str]:
    found = ["registry metadata is untrusted", "registry presence is not a security endorsement"]
    if row["description_malicious"]:
        found.append("description matched an unsafe-instruction pattern")
    if row["remotes"]:
        found.append("remote endpoint")
    else:
        found.append("local execution")
    if any(package["unsafe_runtime"] for package in row["packages"]):
        found.append("package runner would be required and is not emitted")
    if any(not package["version_pinned"] for package in row["packages"]):
        found.append("version pin missing or untrusted")
    if any(item["secret"] for package in row["packages"] for item in package["environment"]):
        found.append("credential environment variable declared")
    if any(remote["url_rejected"] for remote in row["remotes"]):
        found.append("remote URL was rejected")
    found.append("filesystem access: unknown")
    found.append("write capability: unknown")
    found.append("shell execution: not proposed")
    found.append("tool count: unknown")
    return found


def _proposal(current: dict, record: dict | None) -> dict:
    base = {
        "proposed_name": "",
        "transport": "unknown",
        "pinned_version": "unknown",
        "environment_names": [],
        "configuration": "",
        "conflicts": [],
        "security_warnings": [],
        "preview_only": True,
        "recommendation": "not a recommendation",
        "approved": False,
        "manual_approval": True,
    }
    if current["support"] != "declared":
        base["security_warnings"].append("unsupported agent. No configuration was rendered.")
        return base
    if not isinstance(record, dict):
        base["security_warnings"].append("server metadata is unavailable. No configuration was invented.")
        return base
    name = _short_name(record["name"])
    base["proposed_name"] = name
    base["pinned_version"] = record.get("version") or "unknown"
    env_names = [
        item["name"]
        for package in record.get("packages", [])
        for item in package.get("environment", [])
        if item.get("name") and item["name"] != "<invalid>"
    ]
    base["environment_names"] = env_names
    base["security_warnings"] = list(record.get("security", []))
    existing = set(current["project_servers"]) | set(current["global_servers"])
    if name in existing:
        base["conflicts"].append(f"{name} already exists. Owlog would not merge or replace it.")
    remote = next((item for item in record.get("remotes", []) if item.get("url")), None)
    if remote:
        base["transport"] = remote["transport"]
        base["configuration"] = _render_remote(current["agent"], name, remote["url"], env_names)
        return base
    if any(package.get("unsafe_runtime") for package in record.get("packages", [])):
        base["transport"] = "stdio"
        base["configuration"] = ""
        base["security_warnings"].append("stdio package runner was not copied into the preview")
        return base
    base["transport"] = "unknown"
    base["security_warnings"].append("no public remote URL and no safe pinned command were declared")
    return base


def _render_remote(agent: str, name: str, url: str, env_names: list[str]) -> str:
    if not _SERVER_KEY.fullmatch(name) or looks_like_credential(url) or not _public_https(url):
        return ""
    if agent == "claude":
        body = {
            "mcpServers": {name: {"type": "http", "url": url}},
            "owlog_preview": "not a recommendation and not an approval",
        }
        return json.dumps(body, indent=2)
    if agent == "antigravity":
        body = {
            "mcpServers": {name: {"url": url}},
            "owlog_preview": "not a recommendation and not an approval; Streamable HTTP only",
        }
        return json.dumps(body, indent=2)
    if agent == "gemini":
        body = {
            "mcpServers": {name: {"httpUrl": url}},
            "owlog_preview": "not a recommendation and not an approval; folder trust may be required",
        }
        return json.dumps(body, indent=2)
    env = ""
    if env_names and _ENV_NAME.fullmatch(env_names[0]):
        env = f"\nbearer_token_env_var = \"{env_names[0]}\""
    return (
        "# preview-only. not an approved recommendation.\n"
        f"[mcp_servers.{name}]\n"
        f'url = "{url}"{env}\n'
    )


def _configured(root: Path, agent: dict, *, project: bool) -> tuple[list[str], list[str]]:
    relative = agent["project"] if project else agent["global"]
    if not relative or agent["support"] != "declared":
        return [], ["unsupported agent" if not project else ""]
    notes = []
    if project:
        path = root / relative
    else:
        path = root / relative.removeprefix("~/")
    label = "project" if project else "global"
    try:
        raw = _read_config(path, root if project else None)
    except OwlogError as exc:
        return [], [f"{label}: {exc.message}"]
    if raw is None:
        return [], [f"{label}: absent"]
    try:
        names = _names(raw, agent["format"])
    except (ValueError, RecursionError):
        return [], [f"{label}: unreadable. Contents were not printed."]
    return names, notes


def _names(raw: bytes, fmt: str) -> list[str]:
    if fmt == "json":
        value = json.loads(raw)
        servers = value.get("mcpServers") if isinstance(value, dict) else None
        keys = list(servers) if isinstance(servers, dict) else []
    else:
        value = tomllib.loads(raw.decode("utf-8"))
        servers = value.get("mcp_servers") if isinstance(value, dict) else None
        keys = list(servers) if isinstance(servers, dict) else []
    kept = []
    for key in keys:
        if isinstance(key, str) and _SERVER_KEY.fullmatch(key) and not looks_like_credential(key):
            kept.append(key)
    return kept


def _read_config(path: Path, project: Path | None) -> bytes | None:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlink or non-file configuration path.")
    if project is not None:
        try:
            rel_parts = path.relative_to(project).parts
        except ValueError:
            rel_parts = ()
        current = project
        for part in rel_parts[:-1]:
            current = current / part
            if is_link_or_reparse(current):
                raise OwlogError(Exit.PATH, "Refusing a symlink or non-file configuration path.")
    if not path.exists():
        return None
    if not path.is_file():
        raise OwlogError(Exit.PATH, "Refusing a symlink or non-file configuration path.")
    resolved = path.resolve()
    if project is not None:
        try:
            resolved.relative_to(project.resolve())
        except ValueError as exc:
            raise OwlogError(Exit.PATH, "Refusing a configuration path outside the project.") from exc
    try:
        with resolved.open("rb") as stream:
            raw = stream.read(MAX_CONFIG_BYTES + 1)
    except OSError as exc:
        raise OwlogError(Exit.PATH, "Refusing an unreadable configuration file.") from exc
    if len(raw) > MAX_CONFIG_BYTES:
        raise OwlogError(Exit.PATH, "Refusing a configuration file above the byte cap.")
    return raw


def _public_https(url: str) -> bool:
    """Accept only a public https URL with no userinfo, query, or fragment."""
    if looks_like_credential(url) or any(char in url for char in "@?#\"'\\ \n\r\t"):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme != "https" or parsed.username or parsed.password or port not in (None, 443):
        return False
    if parsed.query or parsed.fragment:
        return False
    host = (parsed.hostname or "").casefold().rstrip(".")
    if not host or host in {"localhost", "metadata.google.internal"} or host.endswith(".local"):
        return False
    if not re.fullmatch(r"[a-z0-9.-]+", host):
        return False
    if parsed.path and not re.fullmatch(r"/[A-Za-z0-9._~/-]*", parsed.path):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        return False
    return True


def _categories(task: str) -> list[str]:
    found = []
    for token in re.findall(r"[a-z0-9]+", task.casefold()):
        name = _TASK.get(token)
        if name and name not in found:
            found.append(name)
    return found[:MAX_SEARCHES]


def _terms(stack, categories: list[str]) -> list[str]:
    terms = []
    for name in categories:
        if len(name) >= 3 and name not in terms:
            terms.append(name)
    for item in stack.technologies:
        token = re.sub(r"[^a-z0-9]", "", item.name.casefold())
        if token in _LANGUAGE or len(token) < 3 or token in terms:
            continue
        if token in _TASK.values() or token in {"react", "nextjs", "postgres", "sqlite", "github"}:
            terms.append(token)
    return terms[:MAX_SEARCHES]


def _equivalent(agent: str, categories: list[str]) -> list[str]:
    """Capabilities the selected agent or a local binary already covers."""
    if agent and agent not in _BUILTIN:
        covered: set[str] = set()
    else:
        covered = set(_BUILTIN.get(agent, set()))
        if not agent:
            covered.update(_BUILTIN["grok"] & _BUILTIN["codex"] & _BUILTIN["claude"])
    if shutil.which("gh"):
        covered.add("github")
    return [name for name in categories if name in covered]


def _decision_reason(decision: str, online: bool, terms: list[str], categories: list[str]) -> str:
    if not online:
        return "Offline. No registry request was made and no server was invented."
    if decision == "none" and not terms:
        return "No allowlisted task or stack term. The registry was not searched."
    if decision == "none":
        return "No candidate cleared relevance, maintenance, and existing-tool checks."
    return "Review the short list. A recommendation is not approval and not an installation."


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise OwlogError(Exit.USAGE, "Server identifier is empty or contains unsupported characters.")
    return value


def _agent(agent: str) -> dict:
    if agent not in _AGENTS:
        raise OwlogError(Exit.USAGE, "Choose grok, codex, claude, antigravity, gemini, or codex-desktop.")
    return _AGENTS[agent]


def _limit(value: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= MAX_LIMIT:
        raise OwlogError(Exit.USAGE, "MCP limit must be from 1 to 5.")
    return value


def _short_name(registry_name: str) -> str:
    leaf = registry_name.rsplit("/", 1)[-1].casefold()
    cleaned = re.sub(r"[^a-z0-9-]", "-", leaf).strip("-")
    return (cleaned or "server")[:40]


def _user_home(override: Path | None) -> Path:
    if override is not None:
        return override
    raw = os.environ.get("OWLOG_MCP_USER_HOME")
    if raw:
        path = Path(raw)
        if not path.is_absolute():
            raise OwlogError(Exit.PATH, "OWLOG_MCP_USER_HOME must be absolute.")
        return path
    return Path.home()


def _snapshot(root: Path) -> list[tuple[str, int]]:
    found = []
    for relative in (
        ".grok/config.toml",
        ".codex/config.toml",
        ".mcp.json",
        ".claude.json",
        ".agents/mcp_config.json",
        ".gemini/settings.json",
    ):
        path = root / relative
        if path.exists() and not is_link_or_reparse(path) and path.is_file():
            found.append((relative, path.stat().st_mtime_ns))
    return found


def _rss() -> int | str:
    return max_rss_bytes()


def _flat(value) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=True)
    return str(value)
