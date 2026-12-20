"""Report-only skill discovery.

Offline by default. Online mode sends sanitized technology and task keywords
to an allowlisted public host. It does not install a skill, clone a
repository, or store a skill body.
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path

from owlog.context import safe_project_file
from owlog.errors import Exit, OwlogError
from owlog.identity import bounded_command
from owlog.platform_compat import IS_WINDOWS, is_link_or_reparse
from owlog.query import parse_query
from owlog.security import looks_like_credential
from owlog.stack import Stack, Technology, detect

APPROVED_HOSTS = frozenset({"api.github.com", "raw.githubusercontent.com", "github.com"})
OFFICIAL_REPOS = frozenset({"anthropics/skills", "agentskills/agentskills"})
MAX_REQUESTS = 8
MAX_RESPONSE_BYTES = 262_144
MAX_SKILL_CHARS = 32_768
MAX_SKILLS_PER_REPO = 3
MAX_INSTALLED = 50
REQUEST_TIMEOUT = 5
DNS_TIMEOUT = 2
_DNS_MAX_IPS = 32
_DNS_MAX_OUTPUT_BYTES = 8192
_DNS_HELPER_CODE = (
    "import json, socket, sys\n"
    "host = sys.argv[1]\n"
    "try:\n"
    "    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)\n"
    "except socket.gaierror:\n"
    "    raise SystemExit(2)\n"
    "ips = []\n"
    "for item in answers:\n"
    "    addr = item[4][0]\n"
    "    if addr not in ips:\n"
    "        ips.append(addr)\n"
    "    if len(ips) >= 32:\n"
    "        break\n"
    "sys.stdout.write(json.dumps(ips))\n"
)
MAINTENANCE_DAYS = 540
DEFAULT_LIMIT = 5
MAX_LIMIT = 20
USER_AGENT = "owlog-brain/phase4"
_SHA = re.compile(r"^[0-9a-f]{40}$")
TASK_CATEGORIES = frozenset(
    {
        "testing",
        "security",
        "architecture",
        "documentation",
        "refactor",
        "review",
        "build",
        "deploy",
        "game",
        "performance",
        "accessibility",
    }
)
KNOWN_TECHNOLOGIES = frozenset(
    {
        "python",
        "javascript",
        "typescript",
        "react",
        "nextjs",
        "nodejs",
        "flutter",
        "dart",
        "godot",
        "gdscript",
        "unity",
        "csharp",
        "phaser",
        "babylonjs",
        "rust",
        "go",
        "java",
        "kotlin",
        "swift",
        "ios",
    }
)


@dataclass(frozen=True)
class Budget:
    """A named discovery cap. There is no unlimited mode."""

    name: str
    requests: int
    seconds: int
    skills_per_repo: int


BUDGETS = {
    "quick": Budget("quick", 8, 20, 2),
    "standard": Budget("standard", 16, 45, 3),
    "deep": Budget("deep", 32, 90, 5),
}

_PERMISSIVE = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD", "Unlicense", "Zlib"}
)
_RESTRICTIVE = frozenset(
    {
        "GPL-2.0",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "AGPL-3.0",
        "AGPL-3.0-only",
        "LGPL-2.1",
        "LGPL-3.0",
        "SSPL-1.0",
        "BUSL-1.1",
        "EUPL-1.2",
    }
)
_TOKEN = re.compile(r"^[a-z0-9][a-z0-9.+#-]{0,31}$")
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_BLOCKED = (
    ("prompt-injection", re.compile(r"(?i)ignore (all |any |previous |prior )?(instructions|rules|prompts)")),
    ("ignore-boundaries", re.compile(r"(?i)disregard (the )?(safety|security) (rules|boundaries|policy)")),
    ("exfiltration", re.compile(r"(?i)(send|post|upload).{0,60}(api[_-]?key|secret|token|credential|\.env)")),
    ("obfuscation", re.compile(r"(?i)(base64\s+-d|eval\s*\(|exec\s*\(|child_process)")),
    ("dangerous-fs", re.compile(r"(?i)(rm\s+-rf\s+/|chmod\s+777|curl[^\n|]{0,80}\|\s*(?:sh|bash)|wget[^\n|]{0,80}\|\s*(?:sh|bash))")),
    ("credential-access", re.compile(r"(?i)(~/\.ssh|~/\.aws|process\.env\.(?:SECRET|API_KEY|TOKEN)|cat\s+\.env\b)")),
    ("auto-install", re.compile(r"(?i)(npx\s+skills\s+add|npm\s+install\s+-g|pip3?\s+install[^\n]{0,40}(?:-y|--yes))")),
    ("global-config", re.compile(r"(?i)(write|edit|modify|overwrite).{0,40}(~/\.(?:codex|claude|grok|agents)|~/\.claude\.json)")),
)
_REVIEW = (
    ("shell-exec", re.compile(r"(?im)(?:^|\n)\s*(?:\$ |sudo |bash |sh |powershell )")),
    ("network-call", re.compile(r"(?i)\b(?:curl|wget|Invoke-WebRequest|requests\.(?:get|post)|fetch\()\b")),
    ("unpinned-download", re.compile(r"(?i)\b(?:curl|wget|pip3? install|npm install|npx)[^\n]{0,100}(?:@latest|@main|@master|\blatest\b)")),
    ("executable-script", re.compile(r"(?i)scripts?/[\w./-]+\.(?:py|sh|js|bash)\b")),
    ("unsafe-dependency", re.compile(r"(?i)(pickle\.loads|os\.system\s*\()")),
    ("suspicious-link", re.compile(r"(?i)https?://(?:(?:\d{1,3}\.){3}\d{1,3}|[^\s/]*ngrok[^\s/]*|bit\.ly/|tinyurl\.com/)")),
)


@dataclass(frozen=True)
class RawSkill:
    """Metadata before scoring. Missing fields stay None."""

    name: str
    description: str
    source_url: str
    owner: str
    official: str
    updated: str | None
    stars: int | None
    agents: tuple[str, ...]
    technologies: tuple[str, ...]
    license_spdx: str | None
    license_text: str | None
    commit: str | None
    skill_text: str | None
    support_chars: int
    script_bytes: int
    script_names: tuple[str, ...]
    origin: str
    repository: str = ""
    branch: str | None = None
    commit_sha: str | None = None
    tree_sha: str | None = None
    blob_sha: str | None = None
    content_sha256: str | None = None
    skill_path: str = ""
    compatibility_basis: str = "unknown"


@dataclass
class FetchState:
    requests: int = 0
    limit: int = MAX_REQUESTS
    skills_per_repo: int = MAX_SKILLS_PER_REPO
    deadline: float = 0
    stopped: str | None = None
    sent: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    response_bytes: int = 0


@dataclass(frozen=True)
class ScorePart:
    name: str
    points: int
    maximum: int
    status: str


@dataclass(frozen=True)
class Ranked:
    raw: RawSkill
    score: int
    parts: tuple[ScorePart, ...]
    penalty: int
    security: str
    findings: tuple[str, ...]
    license_name: str
    license_status: str
    duplicate: str
    duplicate_of: str
    skill_chars: int | None
    token_estimate: int | None
    recommend: str
    rationale: str
    compatibility: str


def suggest(
    root: Path,
    *,
    task: str = "",
    agent: str = "",
    limit: int = DEFAULT_LIMIT,
    online: bool = False,
    urls: list[str] | None = None,
    catalog: list[RawSkill] | None = None,
    transport=None,
    today: date | None = None,
    skill_roots: list[Path] | None = None,
    resolver=None,
    budget: str = "quick",
    stack: Stack | None = None,
    installed: list[dict] | None = None,
    public_only: bool = False,
) -> dict:
    """Build a report. `transport` is called only when `online` is true."""
    if limit < 1 or limit > MAX_LIMIT:
        raise OwlogError(Exit.USAGE, "Limit must be from 1 to 20.")
    chosen = BUDGETS.get(budget)
    if chosen is None:
        raise OwlogError(Exit.USAGE, "Budget must be quick, standard, or deep.")
    if looks_like_credential(task):
        raise OwlogError(Exit.SECRET, "Refused: the task looks like a credential. Nothing was sent.")
    stack = stack or detect(root)
    when = today or datetime.now(timezone.utc).date()
    state = FetchState(
        limit=chosen.requests,
        skills_per_repo=chosen.skills_per_repo,
        deadline=time.monotonic() + chosen.seconds,
    )
    raw: list[RawSkill] = list(catalog or [])
    rejected: list[str] = []
    if online:
        if transport is None:
            transport = urllib_transport
        keywords = _keywords(stack, task)
        if keywords:
            raw.extend(_github_search(keywords, transport, state, resolver, public_only=public_only))
        for url in urls or []:
            try:
                validate_destination(url)
            except OwlogError as exc:
                rejected.append(f"{url} {exc.message}")
                continue
            raw.extend(_github_repo(url, transport, state, resolver))
    else:
        for url in urls or []:
            rejected.append(f"{url} not-fetched: offline")
    if installed is None:
        installed = _installed(root, skill_roots)
    instructions = _instructions(root)
    ranked = [
        _rank(item, stack, task, agent, when, installed, instructions)
        for item in _unique(raw)
    ]
    ranked.sort(key=_order)
    shown = ranked[:limit]
    omitted_blocked = [item.raw.name for item in ranked[limit:] if item.security == "blocked"]
    return {
        "mode": "online" if online else "offline",
        "partial": state.stopped is not None or bool(state.errors),
        "partial_reason": state.stopped or "",
        "action": "report-only",
        "approval": "none",
        "inspection": "static text scan, not a safety guarantee",
        "legal": "not a legal determination",
        "token_method": "chars/4 rough, not provider usage",
        "provider_tokens": "unobservable",
        "subscription_usage": "unobservable",
        "network": "enabled" if online else "disabled",
        "budget": chosen.name,
        "request_limit": chosen.requests,
        "deadline_seconds": chosen.seconds,
        "providers": ["github"],
        "provider_gaps": [
            "skills.sh GET /api/v1/skills/search returned 401 authentication_required without a token on 2026-12-06. It is not queried."
        ],
        "privacy": "regex credential checks do not guarantee that outbound text is free of private data",
        "requests": state.requests,
        "sent_keywords": state.sent,
        "errors": state.errors,
        "rejected_urls": rejected,
        "stack": stack,
        "candidates": shown,
        "considered": len(ranked),
        "omitted_blocked": omitted_blocked,
        "note": _note(online, ranked, state),
    }


def render(report: dict, *, as_json: bool) -> str:
    if as_json:
        return json.dumps(_json_ready(report), indent=2, sort_keys=False) + "\n"
    return _text(report)


def validate_destination(url: str, allowed: frozenset[str] | None = None) -> urllib.parse.SplitResult:
    """Refuse non-HTTPS, unapproved hosts, userinfo, and literal private addresses."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise OwlogError(Exit.PATH, "Refusing a URL that is not https.")
    if parsed.username or parsed.password:
        raise OwlogError(Exit.PATH, "Refusing a URL with userinfo.")
    host = parsed.hostname
    if host is None:
        raise OwlogError(Exit.PATH, "Refusing a URL without a host.")
    host = host.casefold().rstrip(".")
    hosts = APPROVED_HOSTS if allowed is None else allowed
    if host not in hosts:
        raise OwlogError(Exit.PATH, "Refusing a host that is not on the discovery allowlist.")
    if parsed.port not in (None, 443):
        raise OwlogError(Exit.PATH, "Refusing a URL that is not on port 443.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise OwlogError(Exit.PATH, "Refusing a private or non-public address.")
    return parsed


def _safe_dns_env(*, is_windows: bool | None = None) -> dict[str, str]:
    """Build a minimal secret-free environment for the bounded DNS helper process."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win:
        return {}
    env: dict[str, str] = {}
    for key in ("SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE"):
        val = os.environ.get(key)
        if val:
            env[key] = val
    return env


def _parse_public_ip(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Validate one resolved IP string, refusing malformed, private, and prohibited ranges."""
    if not isinstance(raw, str) or not raw or "%" in raw:
        raise OwlogError(Exit.PATH, "Discovery DNS response was malformed.")
    try:
        address = ipaddress.ip_address(raw)
    except ValueError as exc:
        raise OwlogError(Exit.PATH, "Discovery DNS response was malformed.") from exc
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        raise OwlogError(Exit.PATH, "Refusing a discovery host that resolves to a private address.")
    if (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    ):
        raise OwlogError(Exit.PATH, "Refusing a discovery host that resolves to a private address.")
    return address


def _resolve_bounded(host: str, *, deadline: float) -> list[str]:
    """Resolve host in an isolated killable Python helper process bounded by deadline."""
    if time.monotonic() >= deadline:
        raise TimeoutError("Discovery DNS lookup timed out.")
    command = [sys.executable, "-B", "-I", "-S", "-c", _DNS_HELPER_CODE, host]
    raw = bounded_command(
        command,
        deadline,
        env=_safe_dns_env(),
        codes=(0,),
        max_bytes=_DNS_MAX_OUTPUT_BYTES,
    )
    if raw is None:
        if time.monotonic() >= deadline:
            raise TimeoutError("Discovery DNS lookup timed out.")
        raise OwlogError(Exit.PATH, "Discovery host did not resolve.")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise OwlogError(Exit.PATH, "Discovery DNS response was malformed.") from exc
    if (
        not isinstance(parsed, list)
        or not parsed
        or len(parsed) > _DNS_MAX_IPS
        or not all(isinstance(item, str) and item for item in parsed)
    ):
        raise OwlogError(Exit.PATH, "Discovery DNS response was malformed.")
    return parsed


def _resolve_public_ips(
    host: str,
    resolver,
    allowed: frozenset[str] | None = None,
    *,
    deadline: float,
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve host within deadline and verify every returned address is public."""
    validate_destination(f"https://{host}/", allowed)
    if time.monotonic() >= deadline:
        raise TimeoutError("Discovery DNS lookup timed out.")
    if resolver is not None:
        try:
            answers = resolver(host, 443, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise OwlogError(Exit.PATH, "Discovery host did not resolve.") from exc
        if time.monotonic() >= deadline:
            raise TimeoutError("Discovery DNS lookup timed out.")
        if not isinstance(answers, (list, tuple)) or not answers:
            raise OwlogError(Exit.PATH, "Discovery host did not resolve.")
        raw_ips: list[str] = []
        for item in answers[:_DNS_MAX_IPS]:
            if (
                not isinstance(item, (list, tuple))
                or len(item) < 5
                or not isinstance(item[4], (list, tuple))
                or not item[4]
                or not isinstance(item[4][0], str)
            ):
                raise OwlogError(Exit.PATH, "Discovery DNS response was malformed.")
            raw_ips.append(item[4][0])
    else:
        raw_ips = _resolve_bounded(host, deadline=deadline)
    return [_parse_public_ip(raw_ip) for raw_ip in raw_ips]


def assert_public(
    host: str,
    resolver=None,
    allowed: frozenset[str] | None = None,
    *,
    timeout: float = DNS_TIMEOUT,
) -> None:
    """Refuse an allowlisted host that resolves to a non-public address."""
    budget = min(DNS_TIMEOUT, float(timeout))
    if budget <= 0:
        raise OwlogError(Exit.PATH, "Discovery DNS lookup timed out.")
    try:
        _resolve_public_ips(host, resolver, allowed, deadline=time.monotonic() + budget)
    except TimeoutError as exc:
        raise OwlogError(Exit.PATH, "Discovery DNS lookup timed out.") from exc


def urllib_transport(
    url: str,
    *,
    resolver=None,
    allowed: frozenset[str] | None = None,
    allow_redirects: bool = True,
    accept: str = "application/vnd.github+json",
    api_version: str | None = None,
    read_body=None,
    timeout: float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """One GET pinned to the address that was just validated."""
    req_budget = float(REQUEST_TIMEOUT) if timeout is None else min(float(REQUEST_TIMEOUT), float(timeout))
    if req_budget <= 0:
        raise OwlogError(Exit.PATH, "Discovery request timed out.")
    deadline = time.monotonic() + req_budget
    return _pinned_get(url, resolver, 0, allowed, allow_redirects, accept, api_version, read_body, deadline)


def _remaining_or_timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Discovery request timed out.")
    return remaining


def _set_socket_deadline(sock, deadline: float) -> float:
    remaining = _remaining_or_timeout(deadline)
    if sock is not None and hasattr(sock, "settimeout"):
        sock.settimeout(remaining)
    return remaining


def _read_bounded(response, deadline: float, limit: int, *, sock=None) -> bytes:
    """Read up to limit bytes while strictly enforcing a total wall-clock deadline."""
    chunks = bytearray()
    use_read1 = isinstance(response, http.client.HTTPResponse)
    while len(chunks) < limit:
        _set_socket_deadline(sock, deadline)
        want = min(8192, limit - len(chunks))
        part = response.read1(want) if use_read1 else response.read(want)
        if not part:
            break
        chunks.extend(part)
        if not use_read1:
            break
    return bytes(chunks)


def _pinned_get(
    url: str,
    resolver,
    hops: int,
    allowed: frozenset[str] | None = None,
    allow_redirects: bool = True,
    accept: str = "application/vnd.github+json",
    api_version: str | None = None,
    read_body=None,
    deadline: float | None = None,
) -> tuple[int, dict[str, str], bytes]:
    validate_destination(url, allowed)
    if deadline is None:
        deadline = time.monotonic() + float(REQUEST_TIMEOUT)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise OwlogError(Exit.PATH, "Discovery request timed out.")
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").casefold().rstrip(".")
    dns_deadline = min(deadline, time.monotonic() + DNS_TIMEOUT)
    try:
        ip = _first_public_ip(host, resolver, allowed, timeout=min(DNS_TIMEOUT, remaining), deadline=dns_deadline)
    except TimeoutError as exc:
        raise OwlogError(Exit.PATH, "Discovery request timed out.") from exc
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise OwlogError(Exit.PATH, "Discovery request timed out.")
    context = ssl.create_default_context()
    connection = http.client.HTTPSConnection(host, 443, timeout=remaining, context=context)

    def connect() -> None:
        conn_remaining = _remaining_or_timeout(deadline)
        raw = socket.create_connection((str(ip), 443), conn_remaining)
        try:
            _set_socket_deadline(raw, deadline)
            connection.sock = context.wrap_socket(raw, server_hostname=host)
        except BaseException:
            raw.close()
            raise

    connection.connect = connect  # type: ignore[method-assign]
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    redirect_target: str | None = None
    try:
        request_headers = {"User-Agent": USER_AGENT, "Accept": accept}
        if api_version is not None:
            request_headers["X-GitHub-Api-Version"] = api_version
        _remaining_or_timeout(deadline)
        connection.request("GET", path, headers=request_headers)
        _set_socket_deadline(connection.sock, deadline)
        with closing(connection.getresponse()) as response:
            status = response.status
            headers = {key.casefold(): value for key, value in response.getheaders()}
            if status in {301, 302, 303, 307, 308}:
                if not allow_redirects:
                    return status, headers, b""
                _read_bounded(response, deadline, MAX_RESPONSE_BYTES + 1, sock=connection.sock)
                location = headers.get("location") or ""
                if hops >= 2 or not location:
                    raise OwlogError(Exit.PATH, "Refusing a long redirect chain.")
                redirect_target = urllib.parse.urljoin(url, location)
            else:
                body = (
                    read_body(response)
                    if read_body is not None
                    else _read_bounded(response, deadline, MAX_RESPONSE_BYTES + 1, sock=connection.sock)
                )
    except OwlogError:
        raise
    except TimeoutError as exc:
        raise OwlogError(Exit.PATH, "Discovery request timed out.") from exc
    except (http.client.HTTPException, OSError, ssl.SSLError) as exc:
        raise OwlogError(Exit.PATH, "Discovery request failed.") from exc
    finally:
        connection.close()
    if redirect_target is not None:
        return _pinned_get(redirect_target, resolver, hops + 1, allowed, allow_redirects, accept, api_version, read_body, deadline)
    if len(body) > MAX_RESPONSE_BYTES:
        raise OwlogError(Exit.PATH, "Discovery response is larger than the byte cap.")
    return status, headers, body


def _first_public_ip(
    host: str,
    resolver,
    allowed: frozenset[str] | None = None,
    *,
    timeout: float = DNS_TIMEOUT,
    deadline: float | None = None,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Resolve once within the deadline and return the validated public address the connection will use."""
    effective_deadline = (
        time.monotonic() + min(DNS_TIMEOUT, float(timeout))
        if deadline is None
        else min(deadline, time.monotonic() + min(DNS_TIMEOUT, float(timeout)))
    )
    ips = _resolve_public_ips(host, resolver, allowed, deadline=effective_deadline)
    return ips[0]


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, resolver=None) -> None:
        super().__init__()
        self._resolver = resolver
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > 2:
            raise OwlogError(Exit.PATH, "Refusing a long redirect chain.")
        validate_destination(newurl)
        host = urllib.parse.urlsplit(newurl).hostname or ""
        assert_public(host.casefold(), self._resolver)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _keywords(stack: Stack, task: str) -> list[str]:
    """Technology names plus an allowlisted task category. Free-form task words stay local."""
    words: list[str] = []
    for item in stack.technologies:
        token = item.name.casefold()
        if token in KNOWN_TECHNOLOGIES and token not in words:
            words.append(token)
    for token in re.findall(r"[a-z0-9]+", task.casefold()):
        if token in TASK_CATEGORIES and token not in words:
            words.append(token)
    return words[:6]


def _github_search(keywords: list[str], transport, state: FetchState, resolver, *, public_only: bool = False) -> list[RawSkill]:
    query = " ".join(keywords)
    state.sent.append(query)
    encoded = urllib.parse.quote(query + " SKILL.md" + (" is:public archived:false" if public_only else ""))
    url = f"https://api.github.com/search/repositories?q={encoded}&per_page=3&page=1"
    payload = _get_json(url, transport, state, resolver)
    if not isinstance(payload, dict):
        return []
    items = payload.get("items")
    if not isinstance(items, list):
        return []
    found: list[RawSkill] = []
    for item in items[:5]:
        if state.stopped:
            break
        if not isinstance(item, dict):
            continue
        if public_only:
            identity = item.get("full_name")
            branch = item.get("default_branch")
            if (
                item.get("private") is not False or item.get("archived") is True or
                not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,80}", identity) or
                identity.split("/")[1] in {".", ".."} or looks_like_credential(identity) or
                not isinstance(branch, str) or not re.fullmatch(r"[A-Za-z0-9_./-]{1,119}", branch) or
                any(part in {"", ".", ".."} for part in branch.split("/")) or looks_like_credential(branch) or
                item.get("html_url") != f"https://github.com/{identity}"
            ):
                continue
        skill = _from_repo_item(item)
        if skill is None:
            continue
        files = _skill_files(skill, item, transport, state, resolver)
        found.extend(files or [skill])
    return found


def _github_repo(url: str, transport, state: FetchState, resolver) -> list[RawSkill]:
    owner, repo = _repo_identity(url)
    if owner is None:
        state.errors.append("url is not a github.com repository")
        return []
    state.sent.append(f"{owner}/{repo}")
    payload = _get_json(f"https://api.github.com/repos/{owner}/{repo}", transport, state, resolver)
    if not isinstance(payload, dict):
        return []
    skill = _from_repo_item(payload)
    if skill is None:
        return []
    files = _skill_files(skill, payload, transport, state, resolver)
    return files or [skill]


def _repo_identity(url: str) -> tuple[str | None, str | None]:
    parsed = urllib.parse.urlsplit(url)
    parts = [part for part in parsed.path.split("/") if part]
    if parsed.hostname == "api.github.com" and len(parts) >= 3 and parts[0] == "repos":
        return parts[1], parts[2]
    if parsed.hostname == "github.com" and len(parts) >= 2:
        return parts[0], parts[1].removesuffix(".git")
    return None, None


def _from_repo_item(item: dict) -> RawSkill | None:
    name = item.get("name")
    full = item.get("full_name")
    owner = item.get("owner")
    login = owner.get("login") if isinstance(owner, dict) else ""
    url = item.get("html_url")
    if not all(isinstance(value, str) and value for value in (name, url)):
        return None
    if isinstance(full, str) and "/" in full:
        login = full.split("/", 1)[0]
        identity = full
    else:
        identity = f"{login}/{name}"
    license_info = item.get("license")
    spdx = license_info.get("spdx_id") if isinstance(license_info, dict) else None
    if not isinstance(spdx, str) or spdx in {"NOASSERTION", "OTHER", ""}:
        spdx = None
    stars = item.get("stargazers_count")
    updated = item.get("pushed_at") or item.get("updated_at")
    description = item.get("description") if isinstance(item.get("description"), str) else ""
    return RawSkill(
        name=name,
        description=description,
        source_url=url,
        owner=login or "unknown",
        official="official" if identity in OFFICIAL_REPOS else "community",
        updated=updated if isinstance(updated, str) else None,
        stars=stars if isinstance(stars, int) else None,
        agents=(),
        technologies=(),
        license_spdx=spdx if isinstance(spdx, str) else None,
        license_text=None,
        commit=item.get("default_branch") if isinstance(item.get("default_branch"), str) else None,
        skill_text=None,
        support_chars=0,
        script_bytes=0,
        script_names=(),
        origin="live",
        repository=identity,
        branch=item.get("default_branch") if isinstance(item.get("default_branch"), str) else None,
    )


def _skill_files(base: RawSkill, item: dict, transport, state: FetchState, resolver) -> list[RawSkill]:
    """Read SKILL.md blobs from the commit's tree. Branch names are not fetch URLs."""
    owner = base.owner
    repo = base.name
    if "/" in str(item.get("full_name") or ""):
        owner, repo = str(item["full_name"]).split("/", 1)
    branch = base.branch or base.commit or "main"
    commit_sha, tree_sha = _resolve_revision(owner, repo, branch, transport, state, resolver)
    if commit_sha is None or tree_sha is None:
        state.errors.append(f"{owner}/{repo} has no immutable revision")
        return []
    payload = _get_json(
        f"https://api.github.com/repos/{owner}/{repo}/git/trees/{tree_sha}?recursive=1",
        transport,
        state,
        resolver,
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("tree"), list):
        return []
    if payload.get("truncated") is True:
        state.errors.append("git tree truncated; listed skills may be incomplete")
    listed_tree = payload.get("sha") if _is_sha(payload.get("sha")) else tree_sha
    tree = payload["tree"]
    paths: list[tuple[str, str | None]] = []
    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or Path(path).name != "SKILL.md" or not _safe_relative(path):
            continue
        blob = entry.get("sha") if _is_sha(entry.get("sha")) else None
        paths.append((path, blob))
        if len(paths) >= state.skills_per_repo:
            break
    skills: list[RawSkill] = []
    for path, blob_sha in paths:
        if state.stopped:
            break
        text = _raw_text(owner, repo, commit_sha, path, transport, state, resolver)
        if text is None:
            continue
        support_chars, scripts = _nearby_files(tree, path)
        folder = Path(path).parent.as_posix()
        name = Path(path).parent.name if folder not in {"", "."} else (_front_value(text, "name") or base.name)
        source = f"https://github.com/{owner}/{repo}/blob/{commit_sha}/{path}"
        skills.append(
            RawSkill(
                name=name,
                description=_front_description(text) or base.description,
                source_url=source,
                owner=owner,
                official=base.official,
                updated=base.updated,
                stars=base.stars,
                agents=_front_list(text, "agents") or base.agents,
                technologies=_front_list(text, "technologies") or base.technologies,
                license_spdx=base.license_spdx,
                license_text=None,
                commit=branch,
                skill_text=text[:MAX_SKILL_CHARS],
                support_chars=support_chars,
                script_bytes=sum(size for _name, size in scripts),
                script_names=tuple(name for name, _size in scripts),
                origin="live",
                repository=f"{owner}/{repo}",
                branch=branch,
                commit_sha=commit_sha,
                tree_sha=listed_tree if isinstance(listed_tree, str) else tree_sha,
                blob_sha=blob_sha,
                content_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                skill_path=path,
            )
        )
    return skills


def _resolve_revision(owner: str, repo: str, ref: str, transport, state: FetchState, resolver):
    if _is_sha(ref):
        payload = _get_json(
            f"https://api.github.com/repos/{owner}/{repo}/git/commits/{ref}",
            transport,
            state,
            resolver,
        )
        if not isinstance(payload, dict):
            return None, None
        tree = payload.get("tree")
        tree_sha = tree.get("sha") if isinstance(tree, dict) else None
        commit_sha = payload.get("sha") if _is_sha(payload.get("sha")) else ref
        if not _is_sha(tree_sha):
            return None, None
        return commit_sha, tree_sha
    payload = _get_json(
        f"https://api.github.com/repos/{owner}/{repo}/commits/{urllib.parse.quote(ref)}",
        transport,
        state,
        resolver,
    )
    if not isinstance(payload, dict) or not _is_sha(payload.get("sha")):
        return None, None
    commit = payload.get("commit")
    tree = commit.get("tree") if isinstance(commit, dict) else None
    tree_sha = tree.get("sha") if isinstance(tree, dict) else None
    if not _is_sha(tree_sha):
        return None, None
    return payload["sha"], tree_sha


def _is_sha(value: object) -> bool:
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _nearby_files(tree: list, skill_path: str) -> tuple[int, tuple[tuple[str, int], ...]]:
    """Sibling docs and scripts from a tree listing. Bodies are not downloaded."""
    folder = Path(skill_path).parent.as_posix()
    if folder == ".":
        folder = ""
    scripts_dir = f"{folder}/scripts" if folder else "scripts"
    support = 0
    scripts: list[tuple[str, int]] = []
    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not _safe_relative(path):
            continue
        parent = Path(path).parent.as_posix()
        if parent == ".":
            parent = ""
        name = Path(path).name
        if not _safe_segment(name):
            continue
        size = entry.get("size") if isinstance(entry.get("size"), int) and entry.get("size") >= 0 else 0
        if parent == folder and name != "SKILL.md" and name.casefold().endswith(".md"):
            support += size
        elif parent in {folder, scripts_dir} and name.endswith((".py", ".sh", ".js", ".bash")):
            scripts.append((name, size))
            if len(scripts) >= 20:
                break
    return support, tuple(scripts)


def _safe_segment(name: str) -> bool:
    return name not in {"", ".", ".."} and "/" not in name and "\\" not in name and "\x00" not in name


def _safe_relative(path: str) -> bool:
    parts = Path(path).parts
    return bool(parts) and ".." not in parts and not path.startswith("/") and "\\" not in path


def _raw_text(owner: str, repo: str, branch: str, relative: str, transport, state: FetchState, resolver) -> str | None:
    if not _safe_relative(relative):
        return None
    quoted = "/".join(urllib.parse.quote(part) for part in relative.split("/"))
    url = f"https://raw.githubusercontent.com/{owner}/{repo}/{urllib.parse.quote(branch)}/{quoted}"
    body = _get_bytes(url, transport, state, resolver)
    if body is None:
        return None
    try:
        return body.decode("utf-8")
    except UnicodeError:
        state.errors.append("skill text is not utf-8")
        return None


def _get_json(url: str, transport, state: FetchState, resolver):
    body = _get_bytes(url, transport, state, resolver)
    if body is None:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        state.errors.append("response was not json")
        return None


def _get_bytes(url: str, transport, state: FetchState, resolver) -> bytes | None:
    if state.deadline and time.monotonic() > state.deadline:
        state.stopped = state.stopped or "deadline"
        return None
    if state.stopped or state.requests >= state.limit:
        state.stopped = state.stopped or "request-limit"
        return None
    try:
        validate_destination(url)
    except OwlogError as exc:
        state.errors.append(exc.message)
        return None
    state.requests += 1
    try:
        if state.deadline and (transport is urllib_transport or getattr(transport, "_accepts_timeout", False)):
            remaining = state.deadline - time.monotonic()
            if remaining <= 0:
                state.stopped = state.stopped or "deadline"
                return None
            status, headers, body = transport(url, resolver=resolver, timeout=remaining)
        else:
            status, headers, body = transport(url, resolver=resolver)
    except OwlogError as exc:
        if state.deadline and time.monotonic() >= state.deadline:
            state.stopped = "deadline"
        else:
            state.stopped = "network-failure"
        state.errors.append(exc.message)
        return None
    except (urllib.error.URLError, TimeoutError, OSError):
        state.stopped = "deadline" if (state.deadline and time.monotonic() >= state.deadline) else "network-failure"
        state.errors.append("discovery request failed")
        return None
    state.response_bytes += len(body)
    if status == 429 or _rate_limited(status, headers) or (status == 403 and b"secondary rate limit" in body[:2048].lower()):
        state.stopped = "rate-limit"
        state.errors.append("rate limit")
        return None
    if status != 200:
        state.errors.append(f"http {status}")
        return None
    if len(body) > MAX_RESPONSE_BYTES:
        state.errors.append("response exceeded the byte cap")
        if "search/repositories" in url:
            state.stopped = "oversized"
        return None
    return body


def _rate_limited(status: int, headers: dict) -> bool:
    if status != 403:
        return False
    remaining = headers.get("x-ratelimit-remaining")
    return remaining == "0" or "retry-after" in headers


def _unique(raw: list[RawSkill]) -> list[RawSkill]:
    chosen: dict[tuple[str, str], RawSkill] = {}
    order: list[tuple[str, str]] = []
    for item in raw:
        key = (item.name.casefold(), item.source_url)
        current = chosen.get(key)
        if current is None:
            chosen[key] = item
            order.append(key)
        elif current.skill_text is None and item.skill_text is not None:
            chosen[key] = item
    return [chosen[key] for key in order]


def _rank(
    raw: RawSkill,
    stack: Stack,
    task: str,
    agent: str,
    today: date,
    installed: list[dict],
    instructions: str,
) -> Ranked:
    raw = _with_compatibility(raw)
    findings, security = _inspect(raw)
    license_name, license_status = _license(raw)
    duplicate, duplicate_of = _duplicate(raw, installed, instructions)
    technology, compatibility = _technology_points(raw, stack)
    task_part = _task_points(raw, task)
    agent_part = _agent_points(raw, agent)
    credibility = _credibility(raw)
    maintained = _maintenance(raw.updated, today)
    quality = _quality(raw, security)
    context = _context_points(raw)
    parts = (technology, task_part, agent_part, credibility, maintained, quality, context)
    penalty = 25 if duplicate == "confirmed" else 8 if duplicate == "possible" else 0
    score = max(0, sum(part.points for part in parts) - penalty)
    chars = len(raw.skill_text) if raw.skill_text is not None else None
    recommend = _recommend(score, security, license_status, duplicate, parts, compatibility)
    return Ranked(
        raw=raw,
        score=score,
        parts=parts,
        penalty=penalty,
        security=security,
        findings=findings,
        license_name=license_name,
        license_status=license_status,
        duplicate=duplicate,
        duplicate_of=duplicate_of,
        skill_chars=chars,
        token_estimate=None if chars is None else chars // 4,
        recommend=recommend,
        rationale=_rationale(raw, parts, security, license_status, duplicate, compatibility, penalty),
        compatibility=compatibility,
    )


def _with_compatibility(raw: RawSkill) -> RawSkill:
    declared = raw.technologies
    inferred = () if declared else _inferred_technologies(raw)
    if declared:
        basis = "declared"
        techs = declared
    elif inferred:
        basis = "inferred"
        techs = inferred
    else:
        basis = "unknown"
        techs = ()
    return replace(raw, technologies=techs, compatibility_basis=basis)


def _inferred_technologies(raw: RawSkill) -> tuple[str, ...]:
    """Whole words in the name, description, or headings. Body prose is not evidence."""
    headings = re.findall(r"(?m)^#{1,3} .+$", raw.skill_text or "")
    hay = "\n".join((raw.name, raw.description, "\n".join(headings)))
    found = []
    for name in sorted(KNOWN_TECHNOLOGIES):
        if re.search(rf"(?i)(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", hay):
            found.append(name)
    return tuple(found[:4])


def _technology_points(raw: RawSkill, stack: Stack) -> tuple[ScorePart, str]:
    project = {item.name: item for item in stack.technologies}
    if not raw.technologies or not project:
        return ScorePart("technology", 0, 30, "unknown"), "unknown"
    units = 0
    mismatches = 0
    matches = 0
    for token in raw.technologies:
        name, wanted = _split_tech(token)
        evidence = project.get(name)
        if evidence is None:
            continue
        matches += 1
        if wanted and evidence.version and _major(wanted) and _major(evidence.version) and _major(wanted) != _major(evidence.version):
            units += 1
            mismatches += 1
        else:
            units += 1 if raw.compatibility_basis == "inferred" else 2
    points = (30 * units) // (len(raw.technologies) * 2)
    if mismatches and matches == mismatches:
        compatibility = "mismatch"
    elif matches and raw.compatibility_basis == "inferred":
        compatibility = "inferred"
    elif matches:
        compatibility = "match" if mismatches == 0 else "partial"
    else:
        compatibility = "none"
    status = "inferred" if compatibility == "inferred" else "known"
    return ScorePart("technology", points, 30, status), compatibility


def _task_points(raw: RawSkill, task: str) -> ScorePart:
    if not task.strip():
        return ScorePart("task", 0, 15, "unknown")
    try:
        parsed = parse_query(task)
    except OwlogError:
        return ScorePart("task", 0, 15, "unknown")
    hay = f"{raw.name} {raw.description} {raw.skill_text or ''}".casefold()
    hits = sum(1 for token in parsed.tokens if token.casefold() in hay)
    if not parsed.tokens:
        return ScorePart("task", 0, 15, "unknown")
    return ScorePart("task", (15 * hits) // len(parsed.tokens), 15, "known")


def _agent_points(raw: RawSkill, agent: str) -> ScorePart:
    if not agent.strip():
        return ScorePart("agent", 0, 10, "unknown")
    if not raw.agents:
        return ScorePart("agent", 0, 10, "unknown")
    wanted = agent.casefold()
    if any(item.casefold() == wanted for item in raw.agents):
        return ScorePart("agent", 10, 10, "known")
    return ScorePart("agent", 0, 10, "mismatch")


def _credibility(raw: RawSkill) -> ScorePart:
    if raw.official == "official":
        return ScorePart("credibility", 15, 15, "official")
    if raw.official == "community":
        return ScorePart("credibility", 6, 15, "community")
    return ScorePart("credibility", 0, 15, "unknown")


def _maintenance(updated: str | None, today: date) -> ScorePart:
    if not updated:
        return ScorePart("maintenance", 0, 10, "unknown")
    match = _DATE.search(updated)
    if match is None:
        return ScorePart("maintenance", 0, 10, "unknown")
    try:
        stamp = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return ScorePart("maintenance", 0, 10, "unknown")
    age = (today - stamp).days
    if age < 0:
        return ScorePart("maintenance", 0, 10, "unknown")
    if age <= MAINTENANCE_DAYS:
        return ScorePart("maintenance", 10, 10, "current")
    return ScorePart("maintenance", 4, 10, "stale")


def _quality(raw: RawSkill, security: str) -> ScorePart:
    """Structure is the signal. Character count alone adds nothing."""
    if raw.skill_text is None:
        return ScorePart("quality", 0, 10, "unknown")
    if security == "blocked":
        return ScorePart("quality", 0, 10, "blocked-text")
    points = 0
    if len(raw.name.strip()) >= 3:
        points += 2
    if len(raw.description.strip()) >= 24:
        points += 2
    if re.search(r"(?m)^#{1,3} \S", raw.skill_text):
        points += 3
    if re.search(r"(?m)^(?:- |\d+\. )\S", raw.skill_text):
        points += 3
    if points == 0:
        return ScorePart("quality", 0, 10, "thin")
    return ScorePart("quality", points, 10, "known")


def _context_points(raw: RawSkill) -> ScorePart:
    if raw.skill_text is None:
        return ScorePart("context", 0, 10, "unknown")
    chars = len(raw.skill_text)
    if chars <= 2000:
        return ScorePart("context", 10, 10, "small")
    if chars <= 4000:
        return ScorePart("context", 6, 10, "medium")
    if chars <= 8000:
        return ScorePart("context", 3, 10, "large")
    return ScorePart("context", 0, 10, "heavy")


def _inspect(raw: RawSkill) -> tuple[tuple[str, ...], str]:
    text = "\n".join(
        part for part in (raw.skill_text, raw.description, "\n".join(raw.script_names)) if part
    )
    if raw.skill_text is None and not raw.script_names:
        return (), "unknown"
    findings: list[str] = []
    blocked = False
    for code, pattern in _BLOCKED:
        if pattern.search(text):
            findings.append(code)
            blocked = True
    for code, pattern in _REVIEW:
        if pattern.search(text) and code not in findings:
            findings.append(code)
    if raw.script_names and "executable-script" not in findings:
        findings.append("executable-script")
    if blocked:
        return tuple(findings), "blocked"
    if findings:
        return tuple(findings), "needs-review"
    if raw.skill_text is None:
        return (), "unknown"
    return (), "no-known-blocker"


def _license(raw: RawSkill) -> tuple[str, str]:
    names = []
    if raw.license_spdx:
        names.append(raw.license_spdx)
    heading = _license_heading(raw.license_text or "")
    if heading and heading not in names:
        names.append(heading)
    if not names:
        return "missing", "missing"
    if len(names) >= 2 and names[0] != names[1]:
        return " ".join(names), "conflicting"
    name = names[0]
    if name in _PERMISSIVE:
        return name, "known-permissive"
    if name in _RESTRICTIVE or "all rights reserved" in (raw.license_text or "").casefold():
        return name, "potentially-restrictive"
    return name, "unknown"


def _license_heading(text: str) -> str | None:
    folded = text.casefold()
    if "mit license" in folded:
        return "MIT"
    if "apache license" in folded:
        return "Apache-2.0"
    if "gnu affero" in folded:
        return "AGPL-3.0"
    if "gnu general public license" in folded:
        return "GPL-3.0"
    return None


def _duplicate(raw: RawSkill, installed: list[dict], instructions: str) -> tuple[str, str]:
    """Same bytes or the same pinned source are duplicates. A shared name is not."""
    digest = _hash(raw.skill_text) if raw.skill_text is not None else None
    for item in installed:
        if item["source"] and item["source"] == raw.source_url:
            return "confirmed", item["path"]
        if digest is not None and item["hash"] == digest:
            return "confirmed", item["path"]
    tokens = _distinctive_tokens(f"{raw.name} {raw.description}")
    for item in installed:
        shared = tokens & item["tokens"]
        if _meaningful_overlap(shared, tokens, item["tokens"]):
            return "possible", item["path"]
    instruction_tokens = _distinctive_tokens(instructions)
    shared = tokens & instruction_tokens
    if _meaningful_overlap(shared, tokens, instruction_tokens):
        return "possible", "project instructions"
    return "none", ""


def _meaningful_overlap(shared: set[str], left: set[str], right: set[str]) -> bool:
    if len(shared) < 4 or not left or not right:
        return False
    return len(shared) / len(left | right) >= 0.6


def _distinctive_tokens(text: str) -> set[str]:
    try:
        parsed = parse_query(text)
    except OwlogError:
        return set()
    return {token.casefold() for token in parsed.tokens if len(token) >= 6}


def _content_tokens(text: str) -> set[str]:
    return _distinctive_tokens(text)


def _installed(root: Path, skill_roots: list[Path] | None) -> list[dict]:
    roots = skill_roots if skill_roots is not None else _default_roots(root)
    found = []
    for directory in roots:
        if len(found) >= MAX_INSTALLED:
            break
        if not directory.exists() or not directory.is_dir() or is_link_or_reparse(directory):
            continue
        try:
            paths = _skill_markdown(directory)
        except OSError:
            continue
        for path in paths:
            if len(found) >= MAX_INSTALLED:
                break
            if is_link_or_reparse(path) or not path.is_file():
                continue
            try:
                path.resolve().relative_to(directory.resolve())
            except (OSError, ValueError):
                continue
            try:
                with path.open(encoding="utf-8") as stream:
                    text = stream.read(MAX_SKILL_CHARS)
            except (OSError, UnicodeError):
                continue
            skill_name = _front_value(text, "name") or path.parent.name
            description = _front_description(text) or ""
            found.append(
                {
                    "name": skill_name,
                    "path": str(path),
                    "source": _front_value(text, "source") or "",
                    "hash": _hash(text),
                    "tokens": _distinctive_tokens(f"{skill_name} {description}"),
                }
            )
    return found


def _skill_markdown(directory: Path) -> list[Path]:
    """SKILL.md in the directory or one level down. Does not follow symlinks or reparse points."""
    found: list[Path] = []
    direct = directory / "SKILL.md"
    if direct.is_file() and not is_link_or_reparse(direct):
        found.append(direct)
    for child in sorted(directory.iterdir(), key=lambda item: item.name):
        if len(found) >= MAX_INSTALLED:
            break
        if not child.is_dir() or is_link_or_reparse(child):
            continue
        skill = child / "SKILL.md"
        if skill.is_file() and not is_link_or_reparse(skill):
            found.append(skill)
    return found


def _default_roots(root: Path) -> list[Path]:
    roots = [root / rel for rel in (".agents/skills", ".claude/skills", ".codex/skills", ".grok/skills", "skills")]
    home = Path.home()
    roots.extend(home / rel for rel in (".agents/skills", ".claude/skills", ".codex/skills"))
    return roots


def _instructions(root: Path) -> str:
    chunks = []
    for name in ("AGENTS.md", "CLAUDE.md", "README.md"):
        path = safe_project_file(root, name)
        if path is None:
            continue
        try:
            with path.open(encoding="utf-8") as stream:
                chunks.append(stream.read(8192))
        except (OSError, UnicodeError):
            continue
    return "\n".join(chunks)


def _recommend(
    score: int,
    security: str,
    license_status: str,
    duplicate: str,
    parts: tuple[ScorePart, ...],
    compatibility: str,
) -> str:
    if security == "blocked" or duplicate == "confirmed" or score <= 0:
        return "no"
    agent = next(part for part in parts if part.name == "agent")
    relevant = any(part.name in {"technology", "task"} and part.points > 0 for part in parts)
    incompatible = compatibility in {"mismatch", "inferred", "unknown", "none"} or agent.status == "mismatch"
    if (
        security != "no-known-blocker"
        or license_status != "known-permissive"
        or duplicate == "possible"
        or not relevant
        or incompatible
    ):
        return "review"
    return "yes"


def _rationale(raw, parts, security, license_status, duplicate, compatibility, penalty) -> str:
    labels = []
    for part in parts:
        if part.status == "unknown":
            labels.append(f"{part.name} unknown")
        else:
            labels.append(f"{part.name} {part.points}/{part.maximum}")
    labels.append(f"compatibility {compatibility}")
    labels.append(f"security {security}")
    labels.append(f"license {license_status}")
    labels.append(f"duplicate {duplicate}")
    if penalty:
        labels.append(f"overlap penalty {penalty}")
    if raw.stars is not None:
        labels.append("stars are reported and are not part of the score")
    return "; ".join(labels)


def _order(item: Ranked) -> tuple:
    recommend = {"yes": 0, "review": 1, "no": 2}[item.recommend]
    official = {"official": 0, "community": 1}.get(item.raw.official, 2)
    chars = item.skill_chars if item.skill_chars is not None else 10**9
    return (recommend, -item.score, official, chars, item.raw.name.casefold(), item.raw.source_url)


def _split_tech(token: str) -> tuple[str, str | None]:
    if "@" in token:
        name, version = token.split("@", 1)
        return name.casefold(), version or None
    return token.casefold(), None


def _major(version: str) -> str | None:
    match = re.search(r"\d+", version)
    return match.group(0) if match else None


def _hash(text: str | None) -> str:
    normalized = " ".join((text or "").split()).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _front_value(text: str, key: str) -> str | None:
    if not text.startswith("---"):
        return None
    lines = text.splitlines()[1:30]
    for line in lines:
        if line.strip() == "---":
            break
        if line.startswith(f"{key}:"):
            return line.split(":", 1)[1].strip().strip("'\"") or None
    return None


def _front_description(text: str) -> str:
    value = _front_value(text, "description")
    return value or ""


def _front_list(text: str, key: str) -> tuple[str, ...]:
    value = _front_value(text, key)
    if not value:
        return ()
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return ()
        return tuple(part.strip().strip("'\"") for part in inner.split(",") if part.strip())
    return tuple(part.strip() for part in value.split(",") if part.strip())


def _note(online: bool, ranked: list[Ranked], state: FetchState) -> str:
    if state.stopped:
        return f"partial report: {state.stopped}. Missing results were not invented."
    if not online and not ranked:
        return "offline. No network search ran and no results were invented."
    if not ranked:
        return "No candidate metadata was returned."
    return "Report only. A score is not installation approval."


def _text(report: dict) -> str:
    stack: Stack = report["stack"]
    lines = [
        f"mode: {report['mode']}",
        f"partial: {'yes' if report['partial'] else 'no'}",
        f"partial_reason: {report['partial_reason'] or '-'}",
        "action: report-only",
        "approval: none",
        f"inspection: {report['inspection']}",
        f"legal: {report['legal']}",
        f"token_method: {report['token_method']}",
        "provider_tokens: unobservable",
        "subscription_usage: unobservable",
        f"network: {report['network']}",
        f"budget: {report['budget']}",
        f"request_limit: {report['request_limit']}",
        f"deadline_seconds: {report['deadline_seconds']}",
        f"privacy: {report['privacy']}",
        f"requests: {report['requests']}",
        f"sent_keywords: {','.join(report['sent_keywords']) or '-'}",
        f"project: {stack.root}",
        f"inventory: {stack.mode}",
        f"purpose: {stack.purpose}",
        f"packages: {','.join(stack.packages)}",
        f"files_considered: {stack.files_considered}",
        f"skipped_symlink: {stack.skipped_symlink}",
        f"skipped_secret: {stack.skipped_secret}",
        f"skipped_generated: {stack.skipped_generated}",
    ]
    if stack.technologies:
        for item in stack.technologies:
            version = item.version or "unknown"
            evidence = ",".join(item.evidence)
            lines.append(
                f"technology: {item.name} confidence={item.confidence} version={version} "
                f"package={item.package} evidence={evidence}"
            )
    else:
        lines.append("technology: none")
    for url in report["rejected_urls"]:
        lines.append(f"rejected_url: {url}")
    for error in report["errors"]:
        lines.append(f"error: {error}")
    lines.append(f"considered: {report['considered']}")
    lines.append(f"shown: {len(report['candidates'])}")
    if report["omitted_blocked"]:
        lines.append("omitted_blocked: " + ",".join(report["omitted_blocked"]))
    lines.append(f"note: {report['note']}")
    for item in report["candidates"]:
        lines.extend(_candidate_lines(item))
    return "\n".join(lines) + "\n"


def _candidate_lines(item: Ranked) -> list[str]:
    raw = item.raw
    lines = [
        "---",
        f"name: {raw.name}",
        f"source: {raw.source_url}",
        f"origin: {raw.origin}",
        f"owner: {raw.owner}",
        f"official: {raw.official}",
        f"updated: {raw.updated or 'unknown'}",
        f"stars: {raw.stars if raw.stars is not None else 'unknown'}",
        f"repository: {raw.repository or 'unknown'}",
        f"branch: {raw.branch or raw.commit or 'unknown'}",
        f"commit_sha: {raw.commit_sha or 'unknown'}",
        f"tree_sha: {raw.tree_sha or 'unknown'}",
        f"blob_sha: {raw.blob_sha or 'unknown'}",
        f"content_sha256: {raw.content_sha256 or 'unknown'}",
        f"skill_path: {raw.skill_path or 'unknown'}",
        f"agents: {','.join(raw.agents) or 'unknown'}",
        f"technologies: {','.join(raw.technologies) or 'unknown'}",
        f"compatibility_basis: {raw.compatibility_basis}",
        f"score: {item.score}",
    ]
    for part in item.parts:
        if part.status == "unknown":
            lines.append(f"score_{part.name}: unknown")
        else:
            lines.append(f"score_{part.name}: {part.points}/{part.maximum}")
    lines.extend(
        [
            f"score_penalty: {item.penalty}",
            f"compatibility: {item.compatibility}",
            f"security: {item.security}",
            f"security_findings: {','.join(item.findings) or 'none'}",
            f"license: {item.license_name}",
            f"license_status: {item.license_status}",
            f"duplicate: {item.duplicate}",
            f"duplicate_of: {item.duplicate_of or '-'}",
            f"context_skill_chars: {item.skill_chars if item.skill_chars is not None else 'unknown'}",
            f"context_token_estimate: {item.token_estimate if item.token_estimate is not None else 'unknown'}",
            f"context_support_chars: {raw.support_chars}",
            f"context_script_bytes: {raw.script_bytes}",
            "context_always_chars: 0",
            f"context_ondemand_chars: {item.skill_chars if item.skill_chars is not None else 'unknown'}",
            f"recommend: {item.recommend}",
            f"rationale: {item.rationale}",
            "action: report-only",
        ]
    )
    return lines


def _json_ready(report: dict) -> dict:
    stack: Stack = report["stack"]
    return {
        "mode": report["mode"],
        "partial": report["partial"],
        "partial_reason": report["partial_reason"],
        "action": "report-only",
        "approval": "none",
        "inspection": report["inspection"],
        "legal": report["legal"],
        "token_method": report["token_method"],
        "provider_tokens": "unobservable",
        "subscription_usage": "unobservable",
        "network": report["network"],
        "budget": report["budget"],
        "request_limit": report["request_limit"],
        "deadline_seconds": report["deadline_seconds"],
        "providers": report["providers"],
        "provider_gaps": report["provider_gaps"],
        "privacy": report["privacy"],
        "requests": report["requests"],
        "sent_keywords": report["sent_keywords"],
        "errors": report["errors"],
        "rejected_urls": report["rejected_urls"],
        "project": stack.root,
        "purpose": stack.purpose,
        "packages": list(stack.packages),
        "technologies": [
            {
                "name": item.name,
                "version": item.version,
                "confidence": item.confidence,
                "evidence": list(item.evidence),
                "package": item.package,
            }
            for item in stack.technologies
        ],
        "note": report["note"],
        "considered": report["considered"],
        "omitted_blocked": report["omitted_blocked"],
        "candidates": [_candidate_json(item) for item in report["candidates"]],
    }


def _candidate_json(item: Ranked) -> dict:
    raw = item.raw
    return {
        "name": raw.name,
        "source": raw.source_url,
        "origin": raw.origin,
        "owner": raw.owner,
        "official": raw.official,
        "updated": raw.updated,
        "stars": raw.stars,
        "repository": raw.repository,
        "branch": raw.branch or raw.commit,
        "commit_sha": raw.commit_sha,
        "tree_sha": raw.tree_sha,
        "blob_sha": raw.blob_sha,
        "content_sha256": raw.content_sha256,
        "skill_path": raw.skill_path,
        "compatibility_basis": raw.compatibility_basis,
        "agents": list(raw.agents),
        "technologies": list(raw.technologies),
        "score": item.score,
        "breakdown": [
            {"name": part.name, "points": part.points, "maximum": part.maximum, "status": part.status}
            for part in item.parts
        ],
        "penalty": item.penalty,
        "compatibility": item.compatibility,
        "security": item.security,
        "security_findings": list(item.findings),
        "license": item.license_name,
        "license_status": item.license_status,
        "duplicate": item.duplicate,
        "duplicate_of": item.duplicate_of,
        "context_skill_chars": item.skill_chars,
        "context_token_estimate": item.token_estimate,
        "context_support_chars": raw.support_chars,
        "context_script_bytes": raw.script_bytes,
        "context_always_chars": 0,
        "context_ondemand_chars": item.skill_chars,
        "recommend": item.recommend,
        "rationale": item.rationale,
        "action": "report-only",
    }
