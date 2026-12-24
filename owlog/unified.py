"""Task routing across read-only discovery engines."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

from owlog import discover, mcp, repos
from owlog.audit import confirmed_ids
from owlog.errors import Exit, OwlogError
from owlog.evidence import workspace_inventory
from owlog.identity import load_bound_project
from owlog.markdown import Record
from owlog.paths import project_memory
from owlog.platform_compat import deadline_guard
from owlog.query import parse_query
from owlog.search import recall
from owlog.security import looks_like_credential, refuse_overlapping_home
from owlog.stack import Technology, detect, local_capabilities, package_dependencies
from owlog.store import load_record, read_memory

CATEGORIES = ("skills", "mcp", "repos")

_CAT_NAMES = {"skills": "Skills", "mcp": "MCP", "repos": "Repositories"}
_FRAMEWORKS = frozenset({"babylonjs", "phaser", "godot", "unity", "react", "nextjs", "flutter"})
_SERVICE_CLIENTS = {
    "sentry": {"sentry-sdk", "@sentry/browser", "@sentry/node", "@sentry/react"},
    "slack": {"slack-sdk", "@slack/web-api"},
    "github": {"pygithub", "octokit", "@octokit/rest"},
    "postgres": {"pg", "psycopg", "asyncpg"},
}
_DEPENDENCIES = repos._LOCAL_LIBRARIES | frozenset().union(*_SERVICE_CLIENTS.values())
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,80}", re.ASCII)
_IGNORED_QUERY = frozenset({
    "fix", "repair", "implement", "implementation", "add", "new", "please", "bug", "issue", "project",
    "prepare", "concrete", "read", "only", "readonly", "plan", "planning", "feature", "verified",
    "verify", "automated", "without", "modifying", "modify", "files", "file", "using", "use",
    "existing", "local", "workspace", "current", "report", "stop", "create", "build", "make",
    "mode", "following", "tasks", "task", "code", "work", "update", "change", "changes",
})


@dataclass(frozen=True)
class Profile:
    requests: int
    response_bytes: int
    seconds: int
    chars: int


PROFILES = {
    "quick": Profile(8, 512 * 1024, 12, 1750),
    "standard": Profile(12, 1024 * 1024, 20, 2500),
    "deep": Profile(20, 2 * 1024 * 1024, 35, 3200),
}


@dataclass(frozen=True)
class Plan:
    intent: str
    search_task: str
    needs: tuple[tuple[str, str], ...]
    next_action: str
    service: str = ""
    skill_terms: tuple[str, ...] = ()
    read_only: bool = False
    secondary_intents: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()


class ResearchBudget:
    """Charge actual GETs and delivered response body bytes across all engines."""

    def __init__(self, profile: Profile, started: float, *, transport=None, clock=time.monotonic):
        self.profile = profile
        self.deadline = started + profile.seconds
        self.clock = clock
        self.transport = transport
        self.requests = 0
        self.bytes = 0
        self.stopped: str | None = None

    def available(self) -> bool:
        if self.stopped is None:
            if self.clock() >= self.deadline:
                self.stopped = "time limit"
            elif self.requests >= self.profile.requests:
                self.stopped = "request limit"
            elif self.bytes >= self.profile.response_bytes:
                self.stopped = "response byte limit"
        return self.stopped is None

    def _read(self, response) -> bytes:
        accepted = min(discover.MAX_RESPONSE_BYTES, self.profile.response_bytes - self.bytes)
        if response.length is not None and response.length > accepted:
            self.stopped = "response byte limit"
            raise OwlogError(Exit.PATH, "Shared response body limit reached.")
        chunks = bytearray()
        raw_fp = getattr(response, "fp", None)
        raw_sock = getattr(getattr(raw_fp, "raw", None), "_sock", None)
        while not response.isclosed() and len(chunks) < accepted:
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                self.stopped = "time limit"
                raise TimeoutError("Shared research deadline reached.")
            if raw_sock is not None and hasattr(raw_sock, "settimeout"):
                raw_sock.settimeout(remaining)
            part = response.read1(min(8192, accepted - len(chunks)))
            self.bytes += len(part)
            if not part:
                return bytes(chunks)
            chunks.extend(part)
        if not response.isclosed():
            self.stopped = "response byte limit"
            raise OwlogError(Exit.PATH, "Shared response body limit reached.")
        return bytes(chunks)

    def get(self, url: str, *, resolver=None) -> tuple[int, dict, bytes]:
        host = urlsplit(url).hostname
        permitted = mcp.REGISTRY_HOSTS | {"api.github.com", "raw.githubusercontent.com"}
        discover.validate_destination(url, permitted)
        if not self.available():
            raise OwlogError(Exit.PATH, "Shared research budget exhausted.")

        def _mark_timeout() -> None:
            self.stopped = "time limit"

        remaining = self.deadline - self.clock()
        if remaining <= 0:
            self.stopped = "time limit"
            raise TimeoutError("Shared research deadline reached.")
        with deadline_guard(remaining, on_timeout=_mark_timeout):
            self.requests += 1
            if self.transport is None:
                # Redirects would be unmetered nested GETs. Only fixed provider
                # endpoints and the engine's pinned content are fetched.
                raw_readme = host == "api.github.com" and "/readme?" in url
                try:
                    status, headers, body = discover.urllib_transport(
                        url,
                        allowed=permitted,
                        resolver=resolver,
                        allow_redirects=False,
                        read_body=self._read,
                        accept="application/vnd.github.raw+json" if raw_readme else "application/vnd.github+json",
                        api_version="2026-03-10" if host == "api.github.com" else None,
                        timeout=remaining,
                    )
                except OwlogError:
                    if self.clock() >= self.deadline:
                        self.stopped = "time limit"
                        raise TimeoutError("Shared research deadline reached.")
                    raise
            else:
                status, headers, body = self.transport(url)
                remaining_bytes = min(discover.MAX_RESPONSE_BYTES, self.profile.response_bytes - self.bytes)
                self.bytes += min(len(body), remaining_bytes)
                if len(body) > remaining_bytes:
                    self.stopped = "response byte limit"
                    raise OwlogError(Exit.PATH, "Shared response body limit reached.")
            if self.clock() >= self.deadline:
                self.stopped = "time limit"
                raise TimeoutError("Shared research deadline reached.")
            if status == 429 or (status == 403 and (
                headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers or
                b"secondary rate limit" in body[:2048].lower()
            )):
                self.stopped = "provider rate limit"
            return status, headers, body


def _detect_constraints(text: str, words: set[str], *, read_only: bool) -> tuple[str, ...]:
    """Extract only constraints explicitly stated in the caller's task text."""
    constraints: list[str] = []
    if read_only:
        constraints.append("read-only")
    if (
        "no-install" in text
        or bool(re.search(r"\b(?:without|no|avoid|skip|not)\s+(?:installing|install|adding\s+(?:new\s+)?dependencies|new\s+dependencies|dependency\s+installs?)\b", text))
        or ("without" in words and "installing" in words)
    ):
        constraints.append("no-install")
    if (
        "no-network" in text
        or "offline" in words
        or bool(re.search(r"\b(?:without|no|avoid)\s+(?:external\s+)?(?:network|internet|online)\b", text))
        or bool(re.search(r"\b(?:without|no)\s+external\s+requests\b", text))
        or ("network" in words and bool(words & {"no", "without", "avoid"}) and ("network requests" in text or "or network" in text))
    ):
        constraints.append("no-network")
    return tuple(constraints)


def _plan(text: str, stack_names: set[str], target: set[str]) -> Plan:
    words = set(re.findall(r"[a-z0-9]+", text))
    game = bool((stack_names | target) & {"phaser", "babylonjs", "godot", "unity"})
    service = next((name for name in (*_SERVICE_CLIENTS, "browser", "sqlite") if name in words), "")
    if not service and "postgresql" in words:
        service = "postgres"
    alternatives = bool(words & {"alternative", "alternatives", "replace", "replacement"})
    bug = words & {"fix", "bug", "regression", "crash", "repair", "jitter", "debug", "debugging"}
    explicit_access = service and words & {"live", "mcp"}
    mentions_tests = bool(words & {"testing", "test", "tests", "coverage", "e2e"}) or {"end", "to"} <= words
    browser_verify = bool(words & {"browser", "playwright", "e2e"}) and bool(
        words & {"verify", "verification", "verified", "viewport", "matrix"}
    )
    secondary: tuple[str, ...] = ("testing",) if mentions_tests else (("browser-verification",) if browser_verify else ())
    planning = bool(words & {"plan", "planning", "blueprint", "proposal", "design", "spec"})
    read_only_marker = (
        planning
        or "readonly" in words
        or {"read", "only"} <= words
        or {"without", "modifying"} <= words
        or {"do", "not", "modify"} <= words
        or {"no", "edits"} <= words
    )
    constraints = _detect_constraints(text, words, read_only=read_only_marker)
    investigate = bool(words & {"investigate", "investigation", "audit", "triage", "diagnose", "explain"})
    has_build_verb = bool(words & {"add", "build", "create", "implement", "introduce", "develop", "design", "plan", "prepare"})
    has_feature_noun = bool(
        words
        & {
            "feature", "panel", "page", "view", "screen", "dialog", "modal", "form", "dashboard",
            "widget", "component", "endpoint", "route", "handler", "export", "import", "workflow",
            "pipeline", "module", "adapter", "auth", "authentication", "ui", "accessibility",
            "migration", "framework", "service",
        }
    )

    if investigate and not (has_build_verb or alternatives or explicit_access or bool(words & {"fix", "repair"})):
        return Plan(
            "read-only investigation",
            "",
            (),
            "Inspect listed pointers and memory evidence without modifying files.",
            read_only=True,
            constraints=_detect_constraints(text, words, read_only=True),
        )
    if bug and not (alternatives or explicit_access):
        if read_only_marker and not bool(words & {"fix", "repair"}):
            return Plan(
                "read-only investigation",
                "",
                (),
                "Inspect listed pointers and memory evidence without modifying files.",
                read_only=True,
                constraints=constraints,
            )
        return Plan("bug fix", "", (), "Reproduce the failure with the existing project tools.", read_only=read_only_marker, constraints=constraints)
    if words & {"yandex", "ysdk"} and words & {
        "sdk", "readiness", "ready", "cloud", "save", "saves", "storage", "ads", "ad",
        "rewarded", "interstitial", "leaderboard", "platform", "adapter", "auth",
        "integration", "integrate", "lifecycle", "mock", "games",
    }:
        live = bool(words & {"live", "mcp"})
        needs = (("repos", "platform SDK integration"),) + ((("mcp", "live service access"),) if live else ())
        return Plan(
            "platform integration",
            "yandex games sdk",
            needs,
            "Review Yandex Games SDK requirements and platform lifecycle before integrating.",
            service="yandex",
            skill_terms=("yandex", "sdk", "platform"),
            read_only=read_only_marker,
            secondary_intents=secondary,
            constraints=constraints,
        )
    if service and words & {"api", "integration", "integrate", "connect", "client", "mcp", "live", "query", "inspect"}:
        live = bool(words & {"live", "mcp", "query", "inspect"})
        build = bool(words & {"api", "integration", "integrate", "connect", "client"})
        needs = ((("repos", "application integration"),) if build else ()) + ((("mcp", "live service access"),) if live else ())
        feature = {"postgres": "database storage", "sentry": "monitoring", "slack": "messaging",
                   "github": "repository API", "browser": "automation API", "sqlite": "database storage"}[service]
        return Plan(
            "external service integration",
            f"{service} {feature}",
            needs,
            "Confirm the application and agent access requirements separately.",
            service,
            read_only=read_only_marker,
            constraints=constraints,
        )
    if words & {"api", "service"} and words & {"integrate", "integration", "connect"}:
        return Plan("external service integration", "", (), "Name the intended service and the required access.", read_only=read_only_marker, constraints=constraints)
    if words & {"profile", "profiling", "optimize", "optimization", "performance", "latency", "slow"}:
        return Plan(
            "performance optimization",
            "performance profiling",
            (("repos", "reference implementation"), ("skills", "profiling workflow")),
            "Profile the current workload before adding dependencies.",
            skill_terms=("performance", "profiling"),
            read_only=read_only_marker,
            constraints=constraints,
        )
    if words & {"initialize", "bootstrap", "scaffold", "starter", "template"} or {"new", "project"} <= words:
        return Plan(
            "project setup",
            "template reference",
            (("repos", "starter structure"), ("skills", "setup workflow")),
            "Confirm the target stack and review any starter in isolation.",
            skill_terms=("setup", "scaffold", "template"),
            read_only=read_only_marker,
            constraints=constraints,
        )
    if game and words & {"mechanic", "physics", "collision", "animation", "sprite", "navigation", "pathfinding", "multiplayer", "jump", "camera"}:
        topics = (
            ("animation", {"animation", "sprite", "sprites", "tween"}),
            ("physics", {"physics", "collision", "jump"}),
            ("navigation", {"navigation", "pathfinding"}),
            ("networking", {"multiplayer"}),
        )
        topic = next((name for name, aliases in topics if words & aliases), "reference")
        details = " ".join(word for word in ("basic", "sprite", "tween", "advanced", "skeletal", "plugin") if word in words)
        return Plan(
            "game feature",
            f"{topic} {details}".strip(),
            (("repos", "reference implementation"), ("skills", "engine workflow")),
            "Check built-in engine capabilities and prototype the mechanic locally.",
            skill_terms=(topic, "game"),
            read_only=read_only_marker,
            secondary_intents=secondary,
            constraints=constraints,
        )
    # Multi-intent feature planning / implementation MUST run before pure testing so
    # mentioning automated/browser/unit tests does not collapse a feature task into testing.
    is_feature = (has_feature_noun and (has_build_verb or planning)) or bool(
        words & {"feature", "framework", "unfamiliar", "component", "accessibility", "ui", "migration"}
    )
    if is_feature:
        focus = "accessibility" if "accessibility" in words else "ui components" if words & {"ui", "component", "panel", "page", "view", "dashboard"} else "reference"
        if planning or read_only_marker:
            intent = "feature planning"
            next_action = "Draft read-only plan from listed packages, skills, and pointers; skip unrelated test runs."
        elif words & {"accessibility", "migration", "framework"}:
            intent = "framework feature"
            next_action = "Check current framework conventions and verify version support."
        else:
            intent = "feature implementation"
            next_action = "Inspect listed packages, skills, and pointers before editing; reuse local modules."
        skill_terms_list = ["framework", focus.split()[0]]
        for extra in ("export", "auth", "playwright", "browser", "e2e", "testing"):
            if extra in words:
                skill_terms_list.append(extra)
        return Plan(
            intent,
            focus,
            (("skills", "framework workflow"), ("repos", "reference implementation")),
            next_action,
            skill_terms=tuple(dict.fromkeys(skill_terms_list)),
            read_only=planning or read_only_marker,
            secondary_intents=secondary,
            constraints=constraints,
        )
    if mentions_tests or browser_verify:
        browser = bool(words & {"e2e", "browser", "playwright"}) or {"end", "to"} <= words
        scope = "browser" if browser else "unit" if "unit" in words else ""
        terms = ("testing", "playwright", "browser", "e2e") if browser else ("testing", "pytest", "vitest")
        next_action = (
            "Inspect existing test config and listed pointers to plan coverage without modifying files; skip unrelated test runs."
            if read_only_marker
            else "Run the existing tests and identify the uncovered behavior."
        )
        return Plan(
            "testing",
            f"{scope} testing".strip(),
            (("repos", "testing tool"), ("skills", "testing workflow")),
            next_action,
            skill_terms=terms,
            read_only=read_only_marker,
            constraints=constraints,
        )
    return Plan("unclear task", "", (), "Specify the task or missing capability before researching external resources.", read_only=read_only_marker, constraints=constraints)


def _memory_details(
    home: Path,
    root: Path,
    task: str,
    *,
    priority_terms: set[str] | None = None,
    single_terms: set[str] | None = None,
) -> tuple[str, list[Record]]:
    if not home.exists():
        return "no project memory registration", []
    registration = load_bound_project(home, root)
    if registration is None:
        return "no project memory registration", []
    raw_tokens: list[str] = []
    for word in parse_query(task).tokens:
        parts = [p for p in re.split(r"[-_/]+", word) if 2 <= len(p) <= 60] if any(ch in word for ch in "-_/") else [word]
        for part in parts:
            if part not in _IGNORED_QUERY and 2 <= len(part) <= 60 and part not in raw_tokens:
                raw_tokens.append(part)
    if not raw_tokens:
        return "no focused local query", []
    priorities = {term.casefold() for term in (priority_terms or set())}
    singles = {term.casefold() for term in (single_terms or set())}
    preferred = list(dict.fromkeys(word for word in raw_tokens if word.casefold() in priorities))
    base_query = " ".join(raw_tokens[:3])
    broad_query = " ".join(raw_tokens[:6])
    queries: list[str] = []
    for candidate in (" ".join(preferred[:2]) if preferred else "", base_query, broad_query):
        if candidate and candidate not in queries:
            queries.append(candidate)
    # Also include distinctive repo-specific terms (package/skill/capability names) so a
    # multi-concern task still surfaces focused project notes tied to one repo module.
    for word in preferred:
        if word.casefold() in singles and word not in queries and len(queries) < 6:
            queries.append(word)

    memory_dir = project_memory(home, registration.project_id)
    audited = confirmed_ids(home)
    obs_by_id: dict[str, Record] | None = None

    def load_ids_as_records(ids: tuple[str, ...]) -> list[Record]:
        nonlocal obs_by_id
        loaded: list[Record] = []
        for rec_id in ids:
            rec = load_record(memory_dir, "project", rec_id)
            if rec is not None and rec.id in audited and rec.valid_to is None:
                loaded.append(rec)
                continue
            if obs_by_id is None:
                scan = read_memory(memory_dir, "project", audited, home=home)
                obs_by_id = {r.id: r for r in scan.observed}
            if rec_id in obs_by_id:
                loaded.append(obs_by_id[rec_id])
        return loaded

    confirmed_found: list[Record] = []
    observed_found: list[Record] = []
    seen_ids: set[str] = set()
    try:
        for query_str in queries:
            result = recall(home, query_str, project_id=registration.project_id, global_only=False,
                            include_global=False, strict=True, budget=1200, max_records=3)
            ids = result.included_ids
            if not ids:
                relaxed = recall(home, query_str, project_id=registration.project_id, global_only=False,
                                 include_global=False, strict=False, budget=1200, max_records=3)
                ids = relaxed.included_ids
            for rec in load_ids_as_records(ids):
                if rec.id not in seen_ids:
                    seen_ids.add(rec.id)
                    confirmed_found.append(rec)
        for query_str in queries:
            observed = recall(home, query_str, project_id=registration.project_id, global_only=False,
                              include_global=False, strict=False, include_observed=True, budget=1200, max_records=3)
            for rec in load_ids_as_records(observed.included_ids):
                if rec.id not in seen_ids and rec.trust == "observed":
                    seen_ids.add(rec.id)
                    observed_found.append(rec)
    except OwlogError as exc:
        if exc.code != Exit.INDEX:
            raise
        return "project memory index unavailable", []

    if confirmed_found:
        return "relevant project note found", (confirmed_found + observed_found)[:3]
    if observed_found:
        return "matching agent observation found (unconfirmed)", observed_found[:3]
    return "no matching project note", []


def _memory(
    home: Path,
    root: Path,
    task: str,
    *,
    priority_terms: set[str] | None = None,
) -> str:
    status, _records = _memory_details(home, root, task, priority_terms=priority_terms)
    return status


def _matching_local_skills(installed: list[dict], task_words: set[str]) -> list[str]:
    """Return local skill names whose name or distinctive tokens overlap the task."""
    stemmed = _stem_words(task_words) - _IGNORED_QUERY
    if not stemmed:
        return []
    matched: list[str] = []
    for item in installed:
        name = str(item.get("name") or "")
        if not name:
            continue
        words = _stem_words(set(item.get("tokens") or ()) | set(re.findall(r"[a-z0-9]+", name.casefold())))
        if stemmed & words:
            matched.append(name)
    return list(dict.fromkeys(matched))


def _stem_words(words: set[str]) -> set[str]:
    expanded = set(words)
    for word in words:
        if len(word) > 4 and word.endswith("s"):
            expanded.add(word[:-1])
        if len(word) > 5 and word.endswith("ing"):
            expanded.add(word[:-3])
    return expanded


def _existing_skill(installed: list[dict], plan: Plan, technologies: set[str]) -> bool:
    terms = _stem_words(set(plan.skill_terms))
    for item in installed:
        # _installed extracts distinctive description words and a name. A
        # topical match suggests a workflow worth reviewing, not a proof.
        words = _stem_words(set(item["tokens"]) | set(re.findall(r"[a-z0-9]+", item["name"].casefold())))
        if terms & words and (not technologies or technologies & words or bool({"playwright", "yandex"} & terms & words)):
            return True
    return False


def _configured_service(root: Path, service: str, agent: str) -> bool:
    if not service or not agent:
        return False
    names, _ = mcp._configured(root, mcp._agent(agent), project=True)
    aliases = {service, "postgresql"} if service == "postgres" else {service}
    return any(aliases.intersection(re.findall(r"[a-z0-9]+", name.casefold())) for name in names)


def _build_local_context(
    home: Path,
    path: Path,
    *,
    task: str,
    categories: tuple[str, ...] = (),
    profile: str = "quick",
    agent: str = "",
) -> dict:
    chosen = PROFILES.get(profile)
    if chosen is None or any(category not in CATEGORIES for category in categories):
        raise OwlogError(Exit.USAGE, "Invalid discovery profile or category.")
    if not task.strip() or len(task) > 2000:
        raise OwlogError(Exit.USAGE, "Provide a task of 1 to 2,000 characters.")
    if looks_like_credential(task):
        raise OwlogError(Exit.SECRET, "Refused a credential-like task. No request was sent.")
    if agent:
        mcp._agent(agent)
    stack = detect(path, include_purpose=False)
    root = Path(stack.root)
    refuse_overlapping_home(root, home)
    detected = {technology.name for technology in stack.technologies}
    text = task.casefold()
    named = {
        technology for technology in discover.KNOWN_TECHNOLOGIES
        if repos._mentioned(text, repos._ALIASES.get(technology, (technology,)))
    }
    target = named - detected
    plan = _plan(text, detected, target)
    research_stack = stack
    if plan.intent in {"project setup", "framework feature", "feature planning", "feature implementation", "game feature"} and target:
        research_stack = replace(stack, technologies=stack.technologies + tuple(
            Technology(name, None, "low", (), ".") for name in sorted(target)
        ))
    pkg_deps = package_dependencies(stack, _DEPENDENCIES)
    dependencies = set().union(*pkg_deps.values()) if pkg_deps else set()
    root_deps = pkg_deps.get(".", set())
    caps = local_capabilities(stack)
    if "playwright" in caps:
        dependencies.add("playwright")
    installed = discover._installed(root, [location for location in discover._default_roots(root) if location.is_relative_to(root)])
    repo_terms: set[str] = set()
    for pkg in stack.packages:
        if pkg != ".":
            repo_terms.update(w for w in re.findall(r"[a-z0-9]+", pkg.casefold()) if len(w) >= 3)
    for item in installed:
        repo_terms.update(w for w in re.findall(r"[a-z0-9]+", str(item.get("name") or "").casefold()) if len(w) >= 3)
    priority_terms = detected | set(caps) | {"yandex", "playwright", "phaser", "babylon"} | repo_terms
    single_terms = repo_terms | set(caps) | {"yandex", "playwright", "phaser", "babylon"}
    memory, matched_memory_records = _memory_details(
        home, root, text, priority_terms=priority_terms, single_terms=single_terms
    )
    inventory = workspace_inventory(
        stack,
        text,
        installed_skills=installed,
        memory_records=matched_memory_records,
    )
    controlled = " ".join([plan.search_task, *sorted(named or detected & _FRAMEWORKS)]).strip()
    if repos._mentioned(text, ("playwright",)):
        controlled = (controlled + " playwright").strip()
    for aliases in repos._REQUIREMENTS.values():
        if repos._mentioned(text, aliases):
            controlled = (controlled + " " + aliases[0]).strip()
    if plan.intent == "game feature":
        controlled = (controlled + " game").strip()
    if re.search(r"\b(?:alternative|alternatives|replace|replacement)\b", text):
        controlled = (controlled + " alternative").strip()
    local_repos = repos.suggest(root, task=controlled, stack=research_stack)
    capabilities = list(local_repos["existing_capabilities"])
    next_action = plan.next_action
    skipped = {}
    warnings = []
    if stack.truncated:
        warnings.append("Project inspection hit its file or package cap.")
    needs = []
    task_words = _stem_words(set(re.findall(r"[a-z0-9]+", text)))
    matched_local_skills = _matching_local_skills(installed, task_words)
    has_skill = _existing_skill(installed, plan, detected | target) or (
        bool(matched_local_skills) and plan.intent in {"feature planning", "feature implementation"}
    )
    has_matching_workspace_pkgs = (
        not target
        and "alternative" not in controlled.split()
        and plan.intent in {"feature planning", "feature implementation", "framework feature"}
        and bool(inventory.get("workspace_packages"))
        and any(
            bool(task_words & set(re.findall(r"[a-z0-9]+", f"{p['name']} {p['path']} {' '.join(p.get('symbols', ()))}".casefold())))
            for p in inventory.get("workspace_packages", ())
        )
    )
    for category, need in plan.needs:
        reason = ""
        if categories and category not in categories:
            reason = "category filter"
        elif category == "skills" and local_repos["decision"] == "existing-tools" and plan.intent in {"game feature", "testing"}:
            reason = "existing dependency or engine capability"
            if has_skill:
                capabilities.append("matching project workflow skill")
        elif category == "skills" and has_skill:
            reason = "matching project skill"
            capabilities.append("matching project workflow skill")
        elif category == "repos":
            client = dependencies & _SERVICE_CLIENTS.get(plan.service, set())
            root_client = root_deps & _SERVICE_CLIENTS.get(plan.service, set())
            if plan.service == "yandex" and "yandex-sdk" in caps and "alternative" not in controlled.split():
                reason = "existing platform adapter"
                capabilities.append("existing Yandex SDK adapter")
                next_action = "Use the existing project Yandex SDK adapter and local mock verification."
            elif client and "alternative" not in controlled.split() and (len(stack.packages) == 1 or bool(root_client)):
                reason = "existing application client"
                capabilities.append("existing application client")
            elif has_matching_workspace_pkgs:
                reason = "existing workspace packages"
                pkg_names = [p["name"] for p in inventory.get("workspace_packages", ())[:3]]
                if pkg_names:
                    capabilities.append("workspace packages: " + ", ".join(pkg_names))
            elif local_repos["decision"] == "existing-tools":
                reason = "existing dependency or engine capability"
            elif local_repos["decision"] == "insufficient-context":
                reason = "no supported stack and task terms"
        elif category == "mcp":
            if _configured_service(root, plan.service, agent):
                reason = "matching project MCP configuration"
                capabilities.append(f"{plan.service} MCP configured (unverified)")
            elif mcp._equivalent(agent, [plan.service]):
                reason = "existing host tool"
                capabilities.append(f"{plan.service} host tool")
        if reason:
            skipped[category] = reason
        else:
            needs.append((category, need))
    if plan.intent == "performance optimization" and detected & {"babylonjs", "phaser", "godot", "unity"}:
        capabilities.append("engine diagnostics to check")
    if plan.intent == "performance optimization" and dependencies & {"playwright", "@playwright/test"}:
        capabilities.append("Playwright browser testing")
    if task_words & {"animation", "sprite", "tween"} and "phaser" in detected and not any(
        "phaser" in item.casefold() for item in capabilities
    ):
        capabilities.append("phaser built-in 2D sprite animation")
    if (
        (task_words & {"browser", "e2e", "playwright"} or {"automated", "test"} <= task_words)
        and ("playwright" in caps or bool(dependencies & {"playwright", "@playwright/test"}))
        and not any("playwright" in item.casefold() for item in capabilities)
    ):
        capabilities.append("Playwright browser testing")
    if matched_local_skills and not has_skill:
        capabilities.append("local skills: " + ", ".join(matched_local_skills[:4]))
    for category in CATEGORIES:
        if not any(name == category for name, _ in plan.needs):
            skipped[category] = "no distinct task need"
    return {
        "chosen": chosen,
        "stack": stack,
        "root": root,
        "detected": detected,
        "target": target,
        "plan": plan,
        "research_stack": research_stack,
        "dependencies": dependencies,
        "installed": installed,
        "memory": memory,
        "inventory": inventory,
        "controlled": controlled,
        "local_repos": local_repos,
        "covered": list(dict.fromkeys(capabilities)),
        "next_action": next_action,
        "skipped": skipped,
        "warnings": warnings,
        "needs": needs,
    }


def preview_online_plan(
    home: Path,
    path: Path,
    *,
    task: str,
    categories: tuple[str, ...] = (),
    profile: str = "quick",
    agent: str = "",
) -> dict:
    """Strictly offline preview of exact external services and sanitized search terms."""
    ctx = _build_local_context(home, path, task=task, categories=categories, profile=profile, agent=agent)
    chosen: Profile = ctx["chosen"]
    plan: Plan = ctx["plan"]
    needs: list[tuple[str, str]] = ctx["needs"]
    controlled: str = ctx["controlled"]
    research_stack = ctx["research_stack"]
    detected: set[str] = ctx["detected"]
    target: set[str] = ctx["target"]

    services: list[dict] = []
    transmitted_terms: dict[str, list[str]] = {}
    reasons: list[str] = []

    sanitized_words = [w for w in re.findall(r"[a-z0-9][a-z0-9._-]{0,31}", controlled.casefold()) if w]
    sanitized_tech = sorted((detected | target) & discover.KNOWN_TECHNOLOGIES)[:5]

    for category, need in needs:
        reasons.append(f"{_CAT_NAMES[category]}: {need}")
        if category == "repos":
            repo_terms = list(dict.fromkeys([*sanitized_tech, *sanitized_words]))[:8]
            transmitted_terms["repos"] = repo_terms
            services.append(
                {
                    "host": "api.github.com",
                    "category": "repos",
                    "purpose": f"Read-only public repository search & pinned README metadata ({need})",
                    "transmitted_terms": repo_terms,
                }
            )
        elif category == "skills":
            skill_words = [
                w
                for w in dict.fromkeys([*sanitized_tech, *plan.skill_terms, *(w for w in sanitized_words if w in discover.TASK_CATEGORIES)])
                if w
            ][:8]
            transmitted_terms["skills"] = skill_words
            services.append(
                {
                    "host": "api.github.com",
                    "category": "skills",
                    "purpose": f"Read-only public skill discovery & commit metadata ({need})",
                    "transmitted_terms": skill_words,
                }
            )
            services.append(
                {
                    "host": "raw.githubusercontent.com",
                    "category": "skills",
                    "purpose": "Read-only pinned SKILL.md metadata inspection at exact commit SHA",
                    "transmitted_terms": skill_words,
                }
            )
        elif category == "mcp":
            mcp_terms = [plan.service] if plan.service else []
            transmitted_terms["mcp"] = mcp_terms
            services.append(
                {
                    "host": mcp.REGISTRY_HOST,
                    "category": "mcp",
                    "purpose": f"Read-only official MCP Registry /v0.1 metadata lookup ({need})",
                    "transmitted_terms": mcp_terms,
                }
            )

    online_needed = bool(needs)
    abstention_reason = ""
    if not online_needed:
        if ctx["covered"]:
            abstention_reason = "Existing project capabilities already cover this task — no external search is needed."
        else:
            abstention_reason = "This task can be answered locally without contacting external services."

    return {
        "online_needed": online_needed,
        "abstention_reason": abstention_reason,
        "task_class": plan.intent,
        "profile": profile,
        "categories": list(categories) if categories else list(CATEGORIES),
        "stack": sorted(detected)[:8],
        "existing": ctx["covered"][:6],
        "memory": ctx["memory"],
        "needs": [need for _, need in needs],
        "skipped": ctx["skipped"],
        "services": services,
        "transmitted_terms": transmitted_terms,
        "reasons": reasons,
        "never_transmitted": [
            "Raw project files or source code",
            "Project or global memory notes",
            "Checkpoints and session history",
            "Private local paths",
            "Credentials or environment variables",
            "Raw user task text",
        ],
        "budget": {
            "requests": chosen.requests,
            "response_bytes": chosen.response_bytes,
            "seconds": chosen.seconds,
        },
        "writes": False,
        "network": "disabled",
    }


def analyze(
    home: Path, path: Path, *, task: str, online: bool = False, categories: tuple[str, ...] = (),
    profile: str = "quick", agent: str = "", transport=None, clock=time.monotonic,
) -> dict:
    """Plan locally, then spend one shared budget on the selected engines."""
    started = clock()
    ctx = _build_local_context(home, path, task=task, categories=categories, profile=profile, agent=agent)
    chosen = ctx["chosen"]
    root = ctx["root"]
    detected = ctx["detected"]
    target = ctx["target"]
    plan = ctx["plan"]
    research_stack = ctx["research_stack"]
    dependencies = ctx["dependencies"]
    installed = ctx["installed"]
    memory = ctx["memory"]
    inventory = ctx["inventory"]
    controlled = ctx["controlled"]
    covered = ctx["covered"]
    next_action = ctx["next_action"]
    skipped = dict(ctx["skipped"])
    warnings = list(ctx["warnings"])
    needs = ctx["needs"]
    budget = ResearchBudget(chosen, started, transport=transport, clock=clock)
    recommendations = []
    sources = set()
    searched = []
    duplicates = 0
    for category, need in needs:
        if not online:
            skipped[category] = "offline"
            continue
        if len(recommendations) >= 3 or not budget.available():
            skipped[category] = "research budget or recommendation limit"
            continue
        searched.append(category)
        candidates, notices = _search(category, need, root, plan, controlled, research_stack, dependencies,
                                      installed, agent, profile, budget)
        warnings.extend(notices)
        for candidate, source in candidates:
            if source and source in sources:
                duplicates += 1
                continue
            recommendations.append(candidate)
            if source:
                sources.add(source)
            break
    if budget.stopped:
        warnings.insert(0, f"Partial research: {budget.stopped}.")
    if budget.stopped or any("incomplete evidence" in warning for warning in warnings):
        decision = "partial research"
    elif recommendations:
        decision = "review recommendations"
    elif not needs and covered:
        decision = "existing capabilities sufficient for this plan"
    elif not needs:
        decision = "no external search needed"
    elif not online:
        decision = "local plan only"
    else:
        decision = "no suitable additional resources found"
    report = {
        "mode": "online" if online else "offline", "profile": profile, "character_limit": chosen.chars,
        "task_class": plan.intent, "read_only": plan.read_only,
        "stack": sorted(detected)[:8], "target": sorted(target)[:5],
        "memory": memory, "existing": covered[:6], "needs": [need for _, need in needs],
        "recommendations": recommendations, "searched": searched, "skipped": skipped, "decision": decision,
        "duplicates_removed": duplicates,
        "requests": budget.requests, "response_bytes": budget.bytes, "elapsed_ms": round((clock() - started) * 1000, 2),
        "warnings": list(dict.fromkeys(warnings)),
        "next_action": next_action, "approval": "Discovery only. Review is required before use.",
    }
    if plan.secondary_intents:
        report["secondary_intents"] = list(plan.secondary_intents)
    if plan.constraints:
        report["constraints"] = list(plan.constraints)
    for inv_key in (
        "workspace_packages", "scripts", "runners", "configs", "readiness_gaps",
        "local_skills", "memory_evidence", "stale_refs", "inspect_first",
    ):
        val = inventory.get(inv_key)
        if val:
            report[inv_key] = val
    if inventory.get("inspect_first"):
        report["guidance"] = "Read inspect_first pointers before broad find/grep scans; expand only if incomplete, stale, or contradictory."
    return report


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value) or looks_like_credential(value):
        return ""
    if any(part in {"", ".", ".."} for part in value.split("/")):
        return ""
    return value


def _mcp_source(value: str) -> str:
    parsed = urlsplit(value)
    parts = parsed.path.strip("/").split("/")
    if parsed.hostname == "github.com" and len(parts) >= 2:
        return repos._identity("/".join(parts[:2]).removesuffix(".git")) or ""
    return ""


def _search(category, need, root, plan, task, stack, dependencies, installed, agent, profile, budget):
    rows = []
    warnings = []
    if category == "repos":
        report = repos.suggest(root, task=task, online=True, transport=budget.get, stack=stack,
                               dependencies=dependencies & repos._LOCAL_LIBRARIES, deep=profile == "deep")
        for row in report["recommendations"]:
            name = row["repository"]
            rows.append(({
                "category": category, "name": name, "why": need,
                "evidence": f"{row['classification']}, {row['license']} metadata, pinned README. Compatibility is inferred.",
                "revision": row["revision"], "next": "Check the pinned reference and project requirements.",
                "details": {
                    "classification": row.get("classification", "Reference"),
                    "license": row.get("license") or "Unknown",
                    "maintenance": row.get("maintenance") or "Unknown",
                    "compatibility": row.get("compatibility") or "Inferred compatibility",
                    "evidence_level": "inferred",
                    "security": "Scanned public metadata & pinned README found no blocked patterns. GitHub stars do not prove security.",
                    "overlap": "No matching upstream package detected in local stack.",
                    "source": name,
                    "revision": row.get("revision") or "",
                    "limitations": "Public metadata only; never cloned, installed, or executed.",
                    "stars": row.get("stars"),
                },
            }, name.casefold()))
        if report["excluded"].get("unsafe-remote-content"):
            warnings.append("Repository: unsafe remote text excluded.")
        if report["decision"] in {"partial-results", "search-incomplete"} and not budget.stopped:
            warnings.append("Repository search returned incomplete evidence.")
    elif category == "skills":
        report = discover.suggest(root, task=task, online=True, transport=budget.get, stack=stack, installed=installed,
                                  agent=agent, budget=profile, limit=5, public_only=True)
        if report["omitted_blocked"] or any(row.security == "blocked" for row in report["candidates"]):
            warnings.append("Skill: unsafe remote text excluded.")
        if report["partial"] and not budget.stopped:
            warnings.append("Skill search returned incomplete evidence.")
        for row in report["candidates"]:
            identity = repos._identity(row.raw.repository)
            name = _safe_id(row.raw.name)
            topic = f"{row.raw.name} {row.raw.description}".casefold()
            if (not identity or not name or row.security != "no-known-blocker" or row.duplicate != "none" or
                row.license_status != "known-permissive" or not discover._is_sha(row.raw.commit_sha) or
                row.compatibility in {"mismatch", "none", "unknown"} or
                any(part.name == "agent" and part.status == "mismatch" for part in row.parts) or
                not repos._mentioned(topic, plan.skill_terms) or
                not any(part.name == "task" and part.points > 0 for part in row.parts)):
                continue
            rows.append(({
                "category": category, "name": f"{identity} ({name})", "why": need,
                "evidence": "Pinned skill with permissive metadata. Compatibility and safety need review.",
                "revision": row.raw.commit_sha, "next": "Review the skill through the separate approval workflow.",
                "details": {
                    "classification": "Skill",
                    "license": row.raw.license_spdx or "Permissive (verify upstream)",
                    "maintenance": "Pinned commit revision",
                    "compatibility": str(row.compatibility),
                    "evidence_level": "inferred",
                    "security": "Static metadata scan found no blocked patterns; full quarantine review is required before installation.",
                    "overlap": "No matching local skill detected.",
                    "source": identity,
                    "skill_path": row.raw.skill_path or "SKILL.md",
                    "revision": row.raw.commit_sha or "",
                    "limitations": "Quarantine, static security review, and explicit per-assistant approval are required before installation.",
                },
            }, identity.casefold()))
    else:
        report = mcp.suggest(root, task=plan.service, agent=agent, online=True, transport=budget.get, stack=stack,
                             task_only=True)
        if any(row["description_malicious"] for row in report["considered"]):
            warnings.append("MCP: unsafe remote text excluded.")
        if report["errors"] and not budget.stopped:
            warnings.append("MCP search returned incomplete evidence.")
        aliases = (plan.service, "postgresql") if plan.service == "postgres" else (plan.service,)
        for row in report["candidates"]:
            name = _safe_id(row["name"])
            if not name or not repos._mentioned(f"{name} {row['description']}".casefold(), aliases):
                continue
            rows.append(({
                "category": category, "name": name, "why": need,
                "evidence": "Registry metadata, inferred fit. License and runtime approval pending.",
                "next": "Review permissions and licensing before configuring a server.",
                "details": {
                    "classification": "MCP Server",
                    "license": "Unknown (verify upstream repository)",
                    "maintenance": row.get("version") or "Unknown version",
                    "compatibility": "Inferred fit from task & registry metadata",
                    "evidence_level": "inferred",
                    "security": "Registry presence is not a security endorsement. Never auto-configured or started by OwlogBrain.",
                    "overlap": "No matching configured project MCP server detected.",
                    "source": row.get("repository") or mcp.REGISTRY_ORIGIN,
                    "revision": row.get("version") or "",
                    "limitations": "Read-only inspection and config diff only; OwlogBrain never writes MCP configs or starts servers.",
                },
            }, _mcp_source(row["repository"]).casefold()))
    return rows, warnings


def _format_pkg_summary(pkg: dict) -> str:
    bits: list[str] = [pkg["path"]]
    if pkg.get("deps"):
        bits.append(", ".join(pkg["deps"][:2]))
    if pkg.get("exports"):
        bits.append("exports " + ", ".join(pkg["exports"][:2]))
    head = f"{pkg['name']} [{'; '.join(bits)}]"
    if pkg.get("symbols"):
        return f"{head}: {', '.join(pkg['symbols'][:4])}"
    return head


def _text(report: dict) -> str:
    mode_bits = [report["mode"]]
    if report.get("read_only"):
        mode_bits.append("read-only")
    if report.get("secondary_intents"):
        mode_bits.append("+" + ",".join(report["secondary_intents"]))
    lines = [
        f"Task: {report['task_class']} ({'; '.join(mode_bits)})",
        "Stack: " + (", ".join(report["stack"]) or "unknown"),
    ]
    extra_constraints = [c for c in report.get("constraints", ()) if c != "read-only"]
    if extra_constraints:
        lines.append("Constraints: " + ", ".join(extra_constraints))
    if report["target"]:
        lines.append("Named targets: " + ", ".join(report["target"]))
    mem_ev = report.get("memory_evidence")
    if mem_ev:
        parts = []
        for item in mem_ev:
            tag = f"[{item['trust']}] {item['title']}"
            if item.get("files"):
                tag += " -> " + ", ".join(item["files"])
            parts.append(tag)
        if report["memory"] == "relevant project note found":
            lines.append("Memory: relevant project note found (" + "; ".join(parts) + ")")
        else:
            lines.append("Memory: " + report["memory"])
            lines.append("Memory evidence: " + "; ".join(parts))
    else:
        lines.append("Memory: " + report["memory"])
    if report.get("stale_refs"):
        lines.append("Stale refs (verify): " + ", ".join(report["stale_refs"]))
    has_pkgs = bool(report.get("workspace_packages"))
    has_skills = bool(report.get("local_skills"))
    existing_display = [
        item
        for item in report["existing"]
        if not (has_pkgs and item.startswith("workspace packages:"))
        and not (has_skills and item == "matching project workflow skill")
    ]
    if existing_display:
        lines.append("Existing: " + ", ".join(existing_display))
    if report.get("workspace_packages"):
        lines.append("Packages: " + "; ".join(_format_pkg_summary(p) for p in report["workspace_packages"]))
    tooling_bits = []
    if report.get("runners"):
        tooling_bits.append("runners: " + ", ".join(report["runners"]))
    if report.get("scripts"):
        tooling_bits.append("scripts: " + ", ".join(report["scripts"]))
    if report.get("configs"):
        tooling_bits.append("configs: " + ", ".join(report["configs"]))
    if tooling_bits:
        lines.append("Tooling: " + "; ".join(tooling_bits))
    if report.get("readiness_gaps"):
        lines.append("Readiness gaps: " + ", ".join(report["readiness_gaps"]))
    if report.get("local_skills"):
        lines.append(
            "Skills: " + ", ".join(f"{s['name']} ({s['path']})" for s in report["local_skills"])
        )
    if report.get("inspect_first"):
        lines.append("Inspect first: " + ", ".join(report["inspect_first"]))
    if report.get("guidance"):
        lines.append("Guidance: " + report["guidance"])
    if report["needs"]:
        lines.append("Needs: " + ", ".join(report["needs"]))
    for warning in report["warnings"]:
        lines.append(warning)
    for row in report["recommendations"]:
        lines.append(f"- {_CAT_NAMES[row['category']]}: {row['name']} ({row['why']})")
        lines.append(f"  {row['evidence']}")
        if row.get("revision"):
            lines.append(f"  Commit: {row['revision']}")
        lines.append(f"  {row['next']}")
    if not report["recommendations"]:
        lines.append(report["decision"].capitalize() + ".")
    if report["duplicates_removed"]:
        lines.append(f"Overlapping recommendations removed: {report['duplicates_removed']}")
    skipped_items = [
        f"{_CAT_NAMES[name]} ({reason})"
        for name, reason in report["skipped"].items()
        if not (report["mode"] == "offline" and not report["needs"] and reason == "no distinct task need")
    ]
    if skipped_items:
        lines.append("Skipped: " + ", ".join(skipped_items))
    if report["mode"] != "offline" or report["requests"] or report["response_bytes"]:
        lines.append(f"Network: {report['requests']} requests, {report['response_bytes']} response bytes")
    lines.append("Next: " + report["next_action"])
    lines.append(report["approval"])
    return "\n".join(lines) + "\n"


def _shrink_optional_inventory(view: dict) -> bool:
    """Deterministically trim lower-priority local inventory while preserving readiness gaps, tooling, and pointers."""
    # 1. Trim verbose package metadata (exports, extra symbols, deps) before dropping packages or readiness/tooling.
    pkgs = view.get("workspace_packages")
    if isinstance(pkgs, list) and pkgs:
        for pkg in reversed(pkgs):
            if pkg.get("exports"):
                pkg.pop("exports", None)
                return True
        for pkg in reversed(pkgs):
            if pkg.get("symbols") and len(pkg["symbols"]) > 2:
                pkg["symbols"] = pkg["symbols"][:2]
                return True
        for pkg in reversed(pkgs):
            if pkg.get("deps"):
                pkg.pop("deps", None)
                return True
    # 2. Deduplicate memory_evidence file pointers that already appear in inspect_first.
    inspect_set = set(view.get("inspect_first") or ())
    mem_ev = view.get("memory_evidence")
    if isinstance(mem_ev, list) and inspect_set:
        for item in reversed(mem_ev):
            files = item.get("files")
            if isinstance(files, list) and files:
                filtered = [f for f in files if f.split(" (", 1)[0] not in inspect_set]
                if len(filtered) < len(files):
                    if filtered:
                        item["files"] = filtered
                    else:
                        item.pop("files", None)
                    return True
    # 3. Trim lower-priority scripts and excess list items while keeping readiness_gaps, runners, configs, and top packages.
    for key, min_keep in (
        ("scripts", 0),
        ("memory_evidence", 2),
        ("workspace_packages", 3),
        ("configs", 2),
        ("runners", 3),
        ("memory_evidence", 1),
    ):
        items = view.get(key)
        if isinstance(items, list) and len(items) > min_keep:
            items.pop()
            if not items:
                view.pop(key, None)
            return True
    # 4. Compact remaining package symbols to 1 before trimming readiness_gaps or core pointers.
    if isinstance(pkgs, list) and pkgs:
        for pkg in reversed(pkgs):
            if pkg.get("symbols") and len(pkg["symbols"]) > 1:
                pkg["symbols"] = pkg["symbols"][:1]
                return True
    # 5. Trim core lists gradually only under extreme crowding.
    for key, min_keep in (
        ("workspace_packages", 2),
        ("readiness_gaps", 3),
        ("inspect_first", 3),
        ("configs", 0),
        ("runners", 1),
        ("readiness_gaps", 0),
        ("runners", 0),
        ("workspace_packages", 0),
        ("inspect_first", 2),
        ("local_skills", 0),
        ("stale_refs", 0),
        ("memory_evidence", 0),
        ("inspect_first", 0),
    ):
        items = view.get(key)
        if isinstance(items, list) and len(items) > min_keep:
            items.pop()
            if not items:
                view.pop(key, None)
            return True
    if "guidance" in view:
        view.pop("guidance", None)
        return True
    return False


def render(report: dict, *, as_json: bool = False) -> str:
    """Fit the selected format on record boundaries, preserving critical warnings."""
    view = {
        key: ([dict(item) if isinstance(item, dict) else item for item in val] if isinstance(val, list) else val)
        for key, val in report.items()
    }
    view["recommendations"] = list(report["recommendations"])
    while True:
        if as_json:
            output = json.dumps(view, ensure_ascii=False, separators=(",", ":")) + "\n"
        else:
            output = _text(view)
        if len(output) <= view["character_limit"]:
            return output
        if _shrink_optional_inventory(view):
            continue
        if not view["recommendations"]:
            # Stock metadata and warnings are bounded by the routing table.
            # If a profile is tightened, retain only the result and warnings.
            minimal = {key: view[key] for key in ("task_class", "requests", "response_bytes", "approval", "warnings")}
            return json.dumps(minimal, separators=(",", ":")) + "\n" if as_json else "\n".join(view["warnings"]) + "\n"
        view["recommendations"].pop()
        notice = "Some recommendations omitted by the output limit."
        if notice not in view["warnings"]:
            view["warnings"] = [*view["warnings"], notice]
