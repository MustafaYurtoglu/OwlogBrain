"""Read-only discovery of public GitHub repositories."""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from owlog.discover import (
    BUDGETS,
    KNOWN_TECHNOLOGIES,
    FetchState,
    MAX_SKILL_CHARS,
    ScorePart,
    _BLOCKED,
    _PERMISSIVE,
    _RESTRICTIVE,
    _REVIEW,
    _get_bytes,
    _get_json,
    _is_sha,
    _major,
    urllib_transport,
)
from owlog.errors import Exit, OwlogError
from owlog.security import looks_like_credential
from owlog.stack import Stack, detect, known_dependencies, local_capabilities, package_dependencies

_API = "https://api.github.com"
_HOST = frozenset({"api.github.com"})
_IDENTITY = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,37}[a-z0-9])?/[a-z0-9_.-]{1,80}", re.ASCII | re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")
_ALIASES = {
    "babylonjs": ("babylonjs", "babylon.js", "babylon"),
    "gdscript": ("gdscript",),
    "godot": ("godot", "godotengine"),
    "nextjs": ("nextjs", "next.js"),
    "nodejs": ("nodejs", "node.js"),
    "phaser": ("phaser", "phaserjs"),
    "react": ("react", "reactjs"),
    "unity": ("unity", "unity3d"),
}
_TECH_ORDER = ("babylonjs", "phaser", "godot", "unity", "flutter", "nextjs", "react")
_ENGINES = frozenset({"babylonjs", "phaser", "godot", "unity", "flutter"})
_INTENTS = {
    "animation": ("animation", "animate", "tween", "tweening", "tweens"),
    "physics": ("physics", "collision", "collisions", "rigidbody"),
    "navigation": ("navigation", "pathfinding", "navmesh", "astar"),
    "testing": ("testing", "test", "tests", "pytest", "vitest", "jest", "unittest", "playwright", "e2e"),
    "performance": ("performance", "profiling", "optimization", "benchmark", "profiler"),
    "agent": ("agent", "agents", "toolcalling", "orchestration"),
    "accessibility": ("accessibility", "a11y", "accessible", "wcag", "screen reader", "screen readers", "screen-reader"),
    "storage": ("storage", "database", "persistence", "sqlite"),
    "ui": ("ui", "widget", "widgets", "interface", "components"),
    "networking": ("networking", "multiplayer", "websocket", "websockets"),
    "integration": ("integration", "sdk", "api", "client", "monitoring", "messaging"),
    "template": ("template", "starter", "boilerplate", "scaffold"),
    "reference": ("reference", "demo", "example", "examples", "sample"),
}
# Only these explicit task requirements can refine a search or exclude a weak match.
_REQUIREMENTS = {
    "browser": ("browser", "e2e", "end-to-end", "end to end"),
    "unit": ("unit testing", "unit test", "unit tests", "unittest"),
    "offline": ("offline", "local-first", "local first"),
    "skeletal": ("skeletal", "spine", "bone animation"),
    "screen-reader": ("screen reader", "screen readers", "screen-reader", "voiceover", "talkback"),
    "sentry": ("sentry",),
    "slack": ("slack",),
    "postgres": ("postgres", "postgresql"),
    "github": ("github",),
}
_COVERED = {
    "animation": {"phaser", "babylonjs", "godot", "unity", "flutter"},
    "testing": {"vitest", "jest", "pytest", "playwright"},
}
# Known package-to-upstream mappings. Organization type alone is not an endorsement.
_UPSTREAM = {
    "babylonjs/babylon.js": "babylonjs",
    "godotengine/godot": "godot",
    "phaserjs/phaser": "phaser",
    "flutter/flutter": "flutter",
    "facebook/react": "react",
    "vercel/next.js": "nextjs",
    "vitest-dev/vitest": "vitest",
    "jestjs/jest": "jest",
    "pytest-dev/pytest": "pytest",
    "microsoft/playwright": "playwright",
}
_LOCAL_LIBRARIES = frozenset({"vitest", "jest", "pytest", "playwright", "@playwright/test"})
_MORE = "Review the pinned README, license and dependencies."
_REFERENCE = "Use for reference only. Verify permissions before reusing code."


@dataclass(frozen=True)
class Repository:
    identity: str
    description: str
    topics: tuple[str, ...]
    language: str | None
    license: str | None
    branch: str | None
    stars: int | None
    fork: bool | None
    archived: bool | None
    template: bool | None
    pushed: date | None
    revision: str | None = None
    commit_date: date | None = None
    release_date: date | None = None
    readme: str | None = None


def suggest(
    path: Path, *, task: str, online: bool = False, limit: int = 3, deep: bool = False,
    transport=None, resolver=None, today: date | None = None, stack: Stack | None = None,
    dependencies: set[str] | None = None,
) -> dict:
    if not 1 <= limit <= (5 if deep else 3):
        raise OwlogError(Exit.USAGE, "Use a limit from 1 to 3, or up to 5 with --deep.")
    stack = stack or detect(path, include_purpose=False)
    tech = _technologies(stack)
    task = task[:4000].casefold()
    words = set(_WORD.findall(task))
    intents = [key for key, aliases in _INTENTS.items() if _mentioned(task, aliases)][:2]
    requirements = [key for key, aliases in _REQUIREMENTS.items() if _mentioned(task, aliases)]
    alternative = bool(words.intersection({"alternative", "alternatives", "replace", "replacement"}))
    if dependencies is None:
        pkg_deps = package_dependencies(stack, _LOCAL_LIBRARIES)
        libraries = set().union(*pkg_deps.values()) if pkg_deps else set()
        root_libs = set(pkg_deps.get(".", set()))
    else:
        libraries = set(dependencies)
        root_libs = set(libraries) if len(stack.packages) == 1 else set()
    caps = local_capabilities(stack)
    if "playwright" in caps:
        libraries.add("playwright")
        if "." in caps["playwright"]:
            root_libs.add("playwright")
    if "@playwright/test" in libraries:
        libraries.add("playwright")
    if "@playwright/test" in root_libs:
        root_libs.add("playwright")
    evidenced = {item.name for item in stack.technologies if item.evidence} & KNOWN_TECHNOLOGIES
    installed = evidenced | libraries
    mentioned_tech = {name for name in set(tech) | libraries if _mentioned(task, _ALIASES.get(name, (name,)))}
    covered = _coverage(
        intents,
        words,
        installed,
        single_package=len(stack.packages) == 1,
        root_libraries=root_libs,
        mentioned=mentioned_tech,
        engines=evidenced & _ENGINES,
    )
    state = _budget(deep)
    report = {
        "action": "suggest",
        "technologies": tech,
        "project_packages": len(stack.packages),
        "stack_truncated": stack.truncated,
        "existing_assessed_dependencies": sorted(libraries),
        "task_categories": intents,
        "task_requirements": requirements,
        "existing_capabilities": covered,
        "candidates_examined": 0,
        "excluded": {},
        "recommendations": [],
    }
    if covered and not alternative:
        return _finish(report, online, state, "existing-tools")
    if not tech or not intents:
        return _finish(report, online, state, "insufficient-context")
    if not online:
        return _finish(report, online, state, "offline")
    fetch = transport or _transport
    now = today or datetime.now(timezone.utc).date()
    mentioned = [name for name in tech if _mentioned(task, _ALIASES.get(name, (name,)))]
    found = _search(mentioned or tech, intents, requirements, deep, fetch, state, resolver)
    report["candidates_examined"] = len(found)
    exclusions: dict[str, int] = {}
    eligible = []
    recommended = []
    for repo in found.values():
        evidence = _assessment(repo, stack, intents, alternative, now)
        duplicate = _UPSTREAM.get(repo.identity.casefold()) in installed
        reason = _excluded(repo, evidence, duplicate, requirements)
        if reason:
            exclusions[reason] = exclusions.get(reason, 0) + 1
        else:
            eligible.append((repo, evidence))
    eligible.sort(key=lambda pair: (-pair[1]["score"], pair[0].identity.casefold()))
    # Reserve a commit and README request for each candidate. Releases use the
    # remaining allowance in deep mode. Failed verification does
    # not cause an unbounded search for replacements.
    for repo, _ in eligible[:5 if deep else 3]:
        detailed = _details(repo, fetch, state, resolver, releases=False)
        evidence = _assessment(detailed, stack, intents, alternative, now)
        reason = _excluded(detailed, evidence, False, requirements, require_readme=True)
        if reason:
            exclusions[reason] = exclusions.get(reason, 0) + 1
        else:
            recommended.append((detailed, evidence))
    if deep:
        for index, (repo, _) in enumerate(recommended):
            if state.stopped or state.requests >= state.limit:
                break
            repo = _with_release(repo, fetch, state, resolver)
            recommended[index] = (repo, _assessment(repo, stack, intents, alternative, now))
    report["recommendations"] = [row for _, row in recommended]
    report["recommendations"].sort(key=lambda row: (-row["score"], row["repository"].casefold()))
    report["recommendations"] = report["recommendations"][:limit]
    report["excluded"] = dict(sorted(exclusions.items()))
    decision = "review-candidates" if report["recommendations"] else "no-suitable-repository"
    if state.stopped or "GitHub reported incomplete search results" in state.errors:
        decision = "partial-results" if report["recommendations"] else "search-incomplete"
    return _finish(report, online, state, decision)


def inspect(
    identifiers: list[str], *, online: bool = False, compare: bool = False,
    transport=None, resolver=None, today: date | None = None,
) -> dict:
    count = len(identifiers)
    if (compare and not 2 <= count <= 4) or (not compare and count != 1):
        raise OwlogError(Exit.USAGE, "Inspect takes one public repository. Compare takes two to four.")
    names = [_identity(identifier) for identifier in identifiers]
    if not all(names) or len(set(name.casefold() for name in names if name)) != count:
        raise OwlogError(Exit.USAGE, "Provide distinct public repository identifiers as owner/repository.")
    report = {"action": "compare" if compare else "inspect", "repositories": []}
    state = _budget(deep=True)
    now = today or datetime.now(timezone.utc).date()
    for name in names:
        row = {"repository": name, "status": "offline"}
        if online:
            fetch = transport or _transport
            payload = _get_json(f"{_API}/repos/{name}", fetch, state, resolver)
            repo = _metadata(payload)
            if repo and repo.identity.casefold() == name.casefold():
                row = _assessment(_details(repo, fetch, state, resolver, releases=True), None, [], False, now)
                row["status"] = "public-metadata"
                # There is no project or task context in inspect/compare.
                row.pop("score")
                row.pop("score_parts")
            else:
                row["status"] = "public-metadata-unavailable"
        report["repositories"].append(row)
    decision = "offline" if not online else "partial-results" if state.stopped else "inspect-evidence"
    return _finish(report, online, state, decision)


def _budget(deep: bool) -> FetchState:
    budget = BUDGETS["standard" if deep else "quick"]
    return FetchState(limit=budget.requests, deadline=time.monotonic() + budget.seconds)


def _finish(report: dict, online: bool, state: FetchState, decision: str) -> dict:
    report.update(
        decision=decision, mode="online" if online else "offline", queries=state.sent, requests=state.requests,
        response_bytes=state.response_bytes, stopped=state.stopped, warnings=list(dict.fromkeys(state.errors)),
        remote_evidence="untrusted", writes=False,
    )
    return report


def _transport(url: str, *, resolver=None, timeout: float | None = None):
    # Query and header strings are fixed by the caller. In particular, do not
    # follow a Location supplied by GitHub, even back to another GitHub endpoint.
    accept = "application/vnd.github.raw+json" if "/readme?" in url else "application/vnd.github+json"
    return urllib_transport(
        url, resolver=resolver, allowed=_HOST, allow_redirects=False,
        accept=accept, api_version="2026-03-10", timeout=timeout,
    )


_transport._accepts_timeout = True  # type: ignore[attr-defined]


def _technologies(stack: Stack) -> list[str]:
    observed = {item.name for item in stack.technologies} & KNOWN_TECHNOLOGIES
    return sorted(observed, key=lambda key: (_TECH_ORDER.index(key) if key in _TECH_ORDER else len(_TECH_ORDER), key))


def _coverage(
    intents: list[str],
    words: set[str],
    installed: set[str],
    *,
    single_package: bool = True,
    root_libraries: set[str] | None = None,
    mentioned: set[str] | None = None,
    engines: set[str] | None = None,
) -> list[str]:
    if len(intents) != 1 or words.intersection(
        {"advanced", "beyond", "gaps", "unsupported", "workflow", "integration", "new", "plugin", "skeletal", "spine"}
    ):
        return []
    intent = intents[0]
    root_libs = root_libraries if root_libraries is not None else (installed if single_package else set())
    named = mentioned or set()
    detected_engines = engines if engines is not None else (installed & _ENGINES)
    if intent == "animation":
        if not words.intersection({"basic", "sprite", "sprites", "tween", "tweens", "tweening"}):
            return []
        available = _COVERED["animation"] & installed
        named_engines = named & _ENGINES
        if named_engines and not (named_engines <= available):
            return []
        if not single_package:
            explicit = available & named_engines
            if explicit:
                available = explicit
            elif not detected_engines or not (detected_engines <= _COVERED["animation"]):
                return []
        return sorted(available)
    available = _COVERED.get(intent, set()) & installed
    if intent == "testing":
        if words.intersection({"e2e", "browser", "playwright"}) or {"end", "to"}.issubset(words):
            available &= {"playwright"}
        elif words.intersection({"unit", "unittest"}):
            available -= {"playwright"}
        else:
            return []
        if not single_package:
            available = available & (root_libs | named)
    elif not single_package:
        return []
    return sorted(available)


def _search(tech, intents, requirements, deep, fetch, state, resolver) -> dict[str, Repository]:
    selected = [item for item in tech if item in _TECH_ORDER] or tech
    # The quick budget reserves six requests for three pinned README checks.
    query_pairs = [(selected[0], intents[0])]
    query_pairs.extend((selected[0], intent) for intent in intents[1:])
    query_pairs.extend((name, intents[0]) for name in selected[1:2])
    if deep and len(query_pairs) == 1:
        query_pairs.append(query_pairs[0])
    found = {}
    valid_page = False
    for index, (technology, intent) in enumerate(query_pairs[:3 if deep else 2]):
        if state.stopped:
            break
        terms = " ".join([technology, intent, *requirements[:1]])
        query = f"{terms} archived:false is:public in:name,description,topics"
        page = 2 if index and (technology, intent) == query_pairs[0] else 1
        state.sent.append(query)
        params = urlencode({"q": query, "per_page": 5, "page": page})
        payload = _get_json(f"{_API}/search/repositories?{params}", fetch, state, resolver)
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            continue
        valid_page = True
        if payload.get("incomplete_results") is True:
            state.errors.append("GitHub reported incomplete search results")
        for item in payload["items"][:5]:
            repo = _metadata(item)
            if repo is not None:
                found.setdefault(repo.identity.casefold(), repo)
    if not valid_page and not state.stopped:
        state.stopped = "search-unavailable"
    return found


def _identity(value) -> str | None:
    if not isinstance(value, str) or not _IDENTITY.fullmatch(value) or looks_like_credential(value):
        return None
    if value.split("/")[1] in {".", ".."}:
        return None
    return value


def _timestamp(value) -> date | None:
    if not isinstance(value, str) or len(value) > 35:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        return None


def _text(value, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _boolean(value) -> bool | None:
    return value if type(value) is bool else None


def _metadata(raw) -> Repository | None:
    if not isinstance(raw, dict) or raw.get("private") is not False or raw.get("visibility", "public") != "public":
        return None
    identity = _identity(raw.get("full_name"))
    if not identity:
        return None
    language = _text(raw.get("language"), 30).casefold()
    language = {"c#": "csharp", "c++": "cpp"}.get(language, language)
    license_data = raw.get("license")
    spdx = license_data.get("spdx_id") if isinstance(license_data, dict) else None
    if not isinstance(spdx, str) or not re.fullmatch(r"[A-Za-z0-9.+-]{1,50}", spdx, re.ASCII) or spdx == "NOASSERTION":
        spdx = None
    branch = _text(raw.get("default_branch"), 121)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]{0,119}", branch) or looks_like_credential(branch):
        branch = None
    stars = raw.get("stargazers_count")
    topics = raw.get("topics")
    return Repository(
        identity=identity,
        description=_text(raw.get("description"), 768),
        topics=tuple(topic[:80] for topic in topics[:20] if isinstance(topic, str)) if isinstance(topics, list) else (),
        language=language if language in KNOWN_TECHNOLOGIES else None,
        license=spdx,
        branch=branch,
        stars=stars if type(stars) is int and 0 <= stars <= 1_000_000_000 else None,
        fork=_boolean(raw.get("fork")),
        archived=_boolean(raw.get("archived")),
        template=_boolean(raw.get("is_template")),
        pushed=_timestamp(raw.get("pushed_at")),
    )


def _details(repo: Repository, fetch, state, resolver, *, releases: bool) -> Repository:
    base = f"{_API}/repos/{repo.identity}"
    commits = _get_json(f"{base}/commits?per_page=1", fetch, state, resolver)
    revision = None
    commit_date = None
    if isinstance(commits, list) and commits and isinstance(commits[0], dict):
        head = commits[0]
        if _is_sha(head.get("sha")):
            revision = head["sha"]
            commit = head.get("commit")
            committer = commit.get("committer") if isinstance(commit, dict) else None
            commit_date = _timestamp(committer.get("date")) if isinstance(committer, dict) else None
    readme = None
    if revision:
        body = _get_bytes(f"{base}/readme?ref={revision}", fetch, state, resolver)
        if body and len(body) <= MAX_SKILL_CHARS:
            try:
                readme = body.decode("utf-8")
            except UnicodeError:
                state.errors.append("README was not UTF-8")
        elif body:
            state.errors.append("README exceeded the screening cap")
    detailed = replace(repo, revision=revision, commit_date=commit_date, readme=readme)
    return _with_release(detailed, fetch, state, resolver) if releases and not state.stopped else detailed


def _with_release(repo: Repository, fetch, state, resolver) -> Repository:
    release = _get_json(f"{_API}/repos/{repo.identity}/releases/latest", fetch, state, resolver)
    release_date = _timestamp(release.get("published_at")) if isinstance(release, dict) else None
    return replace(repo, release_date=release_date)


def _mentioned(text: str, aliases: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", text) for alias in aliases)


def _compatibility(repo: Repository, stack: Stack | None, text: str) -> tuple[list[str], str, int]:
    if stack is None:
        return [], "project not supplied", 0
    technologies = _technologies(stack)
    matched = [
        name for name in technologies
        if name == repo.language or _mentioned(text, _ALIASES.get(name, (name,)))
    ]
    engines = _ENGINES.intersection(technologies)
    if not matched or (engines and not engines.intersection(matched)):
        return matched, "insufficient stack evidence", 0

    versioned = {}
    for item in stack.technologies:
        if (item.name in matched and item.version and
            item.name in (_ENGINES - {"flutter"}) | {"react", "nextjs", "python", "typescript"} and
            re.fullmatch(r"[~^]?\d+(?:\.[\dxX*]+){0,2}(?:[.\w-]+)?", item.version)):
            major = _major(item.version)
            if major:
                versioned.setdefault(item.name, set()).add(major)
    signal = False
    for name, local in versioned.items():
        aliases = "|".join(re.escape(alias) for alias in _ALIASES.get(name, (name,)))
        pattern = rf"(?<![a-z0-9])(?:{aliases})[ \t-]+v?(\d{{1,2}})(?!\d)"
        remote = set(re.findall(pattern, text))
        if repo.readme:
            # Only consider version claims introduced by requirements language.
            # Examples, badges and general README keyword matches carry no compatibility weight.
            claims = rf"\b(?:requires?\s+{pattern}|(?:supports?|compatible with)\s+{pattern}\s+only\b)"
            stated = {first or second for first, second in re.findall(claims, repo.readme.casefold())}
            if stated and stated.isdisjoint(local):
                return matched, f"conflicting {name} version claim (README)", 0
        if remote and remote.isdisjoint(local):
            return matched, f"incompatible {name} major-version signal", 0
        signal |= bool(remote & local)
    return matched, "matching major-version signal (inferred)" if signal else "technology match, version unknown", 20 if signal else 13


def _maintenance(repo: Repository, today: date) -> ScorePart:
    # pushed_at is repository-wide, while the commit date comes from the
    # default-branch commit. Neither distinguishes substantive commits from bots.
    latest = repo.commit_date or repo.pushed
    if latest is None or latest > today:
        return ScorePart("maintenance", 0, 15, "unknown")
    age = (today - latest).days
    if age <= 180:
        points, status = 13, "recent"
    elif age <= 540:
        points, status = 8, "aging"
    else:
        points, status = 1, "stale"
    if repo.release_date and 0 <= (today - repo.release_date).days <= 180:
        points += 2
    return ScorePart("maintenance", points, 15, status + (" commit" if repo.commit_date else " push signal"))


def _kind(repo: Repository, text: str, alternative: bool) -> str:
    if alternative:
        return "Alternative"
    if repo.template or _mentioned(text, _INTENTS["template"]):
        return "Template"
    if _mentioned(text, ("plugin", "addon", "add-on", "component", "widget")):
        return "Component"
    if _mentioned(text, ("framework", "library", "sdk", "package")):
        return "Library"
    if _mentioned(text, ("tool", "cli", "runner", "profiler")):
        return "Tool"
    return "Reference"


def _assessment(repo: Repository, stack: Stack | None, intents: list[str], alternative: bool, today: date) -> dict:
    metadata = " ".join((repo.identity, repo.description, *repo.topics)).casefold()
    # Raw content contributes only evidence flags. The report never includes it.
    evidence = metadata + ("\n" + repo.readme.casefold() if repo.readme else "")
    matched_intents = [intent for intent in intents if _mentioned(metadata, _INTENTS[intent])]
    matched_tech, compatibility, compatibility_points = _compatibility(repo, stack, metadata)
    findings = sorted({label for label, pattern in _BLOCKED if pattern.search(evidence)})
    findings.extend(label for label, pattern in _REVIEW if label == "suspicious-link" and pattern.search(evidence))
    permissive = repo.license in _PERMISSIVE
    if permissive:
        license_status = "permissive metadata"
    elif repo.license in _RESTRICTIVE:
        license_status = "restricted or reciprocal terms"
    else:
        license_status = "unknown suitability"
    upstream = _UPSTREAM.get(repo.identity.casefold())
    documented = bool(repo.readme and repo.readme.strip())
    quality = 0 if findings else (11 if documented else 0) + (4 if upstream and repo.fork is False else 0)
    popularity = min(5, int(math.log10(1 + repo.stars))) if repo.stars is not None else 0
    kind = _kind(repo, metadata, alternative)
    cost = {"Reference": "low", "Tool": "medium", "Component": "medium", "Library": "medium",
            "Template": "high", "Alternative": "high"}[kind]
    parts = [
        ScorePart("relevance", min(30, 22 + 8 * (len(matched_intents) - 1)) if matched_intents else 0,
                  30, "task vocabulary match" if matched_intents else "insufficient task evidence"),
        ScorePart("compatibility", compatibility_points, 20, compatibility),
        _maintenance(repo, today),
        ScorePart("quality", quality, 15, "blocked" if findings else "pinned documentation available" if documented else "unknown"),
        ScorePart("license", 10 if permissive else 0, 10, license_status),
        ScorePart("community", popularity, 5, "bounded stars" if repo.stars is not None else "unknown"),
        ScorePart("integration_cost", {"low": 5, "medium": 3, "high": 1}[cost], 5, "estimated " + cost),
    ]
    limitations = ["Dependency requirements and security are unverified."]
    if compatibility == "technology match, version unknown" or compatibility.endswith("(inferred)"):
        limitations.append("Confirm supported versions.")
    if repo.fork is not False:
        limitations.append("Fork status is unknown." if repo.fork is None else "Check fork divergence.")
    if not documented:
        limitations.append("Pinned README unavailable.")
    if findings:
        limitations.append("Suspicious remote text was suppressed.")
    return {
        "repository": repo.identity,
        "url": f"https://github.com/{repo.identity}",
        "classification": kind,
        "benefit": _BENEFITS[kind],
        "score": sum(part.points for part in parts),
        "score_parts": {part.name: {"points": part.points, "maximum": part.maximum, "evidence": part.status}
                        for part in parts},
        "task_matches": matched_intents,
        "requirement_signals": [key for key, aliases in _REQUIREMENTS.items() if _mentioned(metadata, aliases)],
        "technology_matches": matched_tech,
        "compatibility": compatibility,
        "compatibility_verified": False,
        "security_reviewed": False,
        "maintenance": parts[2].status,
        "license": repo.license,
        "license_evidence": "GitHub repository metadata" if repo.license else "unknown",
        "license_suitability": {
            "reference": "metadata or docs review only",
            "redistribution": "review license conditions" if permissive else "reuse not recommended",
            "commercial_integration": "review license and dependencies" if permissive else "reuse not recommended",
        },
        "stars": repo.stars,
        "fork": repo.fork,
        "archived": repo.archived,
        "default_branch": repo.branch,
        "language": repo.language,
        "topic_signals": [name for name in sorted(set(KNOWN_TECHNOLOGIES) | set(_INTENTS))
                          if any(_mentioned(topic.casefold(), (name,)) for topic in repo.topics)],
        "known_upstream": upstream,
        "revision": repo.revision,
        "pinned_readme": documented,
        "documentation_screen": "warning" if findings else "no configured pattern matched" if documented else "not available",
        "commit_date": repo.commit_date.isoformat() if repo.commit_date else None,
        "last_push_date": repo.pushed.isoformat() if repo.pushed else None,
        "latest_release_date": repo.release_date.isoformat() if repo.release_date else None,
        "integration_complexity": cost,
        "limitations": limitations,
        "findings": findings,
        "next_action": (
            "Review the security flags before using this repository." if findings else
            "Review repository metadata and maintenance before use." if repo.archived is not False or not documented else
            _MORE if permissive else _REFERENCE
        ),
    }


def _excluded(repo: Repository, row: dict, duplicate: bool, requirements: list[str], *, require_readme: bool = False) -> str | None:
    if repo.archived is not False:
        return "archived-or-unknown"
    if duplicate:
        return "already-in-stack"
    if row["findings"]:
        return "unsafe-remote-content"
    if repo.license not in _PERMISSIVE:
        return "license-unsuitable-or-unknown"
    if not row["task_matches"]:
        return "weak-relevance"
    if not set(requirements).issubset(row["requirement_signals"]):
        return "insufficient-task-requirement-evidence"
    if row["score_parts"]["compatibility"]["points"] == 0:
        return "compatibility-unverified-or-incompatible"
    if require_readme and (not repo.revision or not row["pinned_readme"]):
        return "pinned-documentation-unavailable"
    if require_readme and row["score"] < 58:
        return "weak-evidence"
    return None


_DECISIONS = {
    "offline": "Offline mode. Use --online to query public GitHub.",
    "existing-tools": "Existing project tools cover this task category.",
    "insufficient-context": "No controlled search terms matched both the project stack and task.",
    "no-suitable-repository": "No repository passed the recommendation checks.",
    "review-candidates": "Review the candidates before integrating anything.",
    "partial-results": "Partial results. The online budget or API stopped the scan.",
    "search-incomplete": "The online scan stopped before a recommendation could be verified.",
    "inspect-evidence": "Public repository evidence for review.",
}
_BENEFITS = {
    "Reference": "Consult the implementation for ideas.",
    "Library": "Evaluate an existing dependency for this task.",
    "Component": "Evaluate the reusable component in isolation.",
    "Template": "Compare starter structure and build conventions.",
    "Tool": "Try the tool in an isolated workflow after review.",
    "Alternative": "Compare migration cost with the existing dependency.",
}


def render(report: dict, *, as_json: bool) -> str:
    if as_json:
        return json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n"
    lines = ["GitHub repository discovery", _DECISIONS[report["decision"]]]
    if report["action"] == "suggest":
        lines.append("Stack: " + (", ".join(report["technologies"]) or "unknown"))
        if report["existing_capabilities"]:
            lines.append("Existing tools: " + ", ".join(report["existing_capabilities"]))
        rows = report["recommendations"]
    else:
        rows = report["repositories"]
    lines.append(f"Network: {report['requests']} requests, {report['response_bytes']} response bytes")
    if report["stopped"]:
        lines.append(f"Stopped: {report['stopped']}")
    if report["warnings"]:
        lines.append("API notes: " + ", ".join(report["warnings"]))
    if report.get("excluded"):
        lines.append("Excluded: " + ", ".join(f"{reason} {count}" for reason, count in report["excluded"].items()))
    for row in rows:
        lines.extend(("", row["repository"]))
        if "classification" not in row:
            lines.append(row["status"])
            continue
        kind = row["classification"]
        score = f", score {row['score']}/100" if "score" in row else ""
        stars = row["stars"] if row["stars"] is not None else "unknown"
        lines.append(f"{kind}{score} | {row['maintenance']} | {row['license'] or 'unknown license'} | {stars} stars")
        if row["task_matches"]:
            lines.append("Matches: " + ", ".join(row["task_matches"] + row["technology_matches"]))
        if report.get("task_requirements"):
            lines.append("Requirement signals: " + ", ".join(report["task_requirements"]))
        lines.append(f"{row['compatibility']} | {row['integration_complexity']} estimated integration complexity")
        if report["action"] != "suggest":
            lines.append(f"Default branch: {row['default_branch'] or 'unknown'} | latest release: {row['latest_release_date'] or 'unknown'}")
            archived = "unknown" if row["archived"] is None else "yes" if row["archived"] else "no"
            fork = "unknown" if row["fork"] is None else "yes" if row["fork"] else "no"
            lines.append(f"Archived: {archived} | fork: {fork}")
        if row["revision"]:
            lines.append(f"Pinned commit: {row['revision']}")
        if row["findings"]:
            lines.append("Flags: " + ", ".join(row["findings"]))
        if "score" in row:
            lines.append(row["benefit"])
        lines.append(row["next_action"])
        lines.append(" ".join(row["limitations"]))
    return "\n".join(lines) + "\n"
