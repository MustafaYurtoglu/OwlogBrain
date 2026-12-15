# Phase 4 — Automatic skill discovery

Status: Implemented and committed locally as `1cc5b6cbd20f9399bf4abb52b78f8cb77febe869`. Report only.
Date: 2026-12-06.

`owlog skills suggest` reports skill candidates for one project. It does not install a skill, copy a skill, change `~/.agents`, `~/.codex`, `~/.claude.json`, or `~/.grok`, or pass an installer's yes flag. Exit code 0 means the report finished. It does not mean a skill is approved or safe. Installation is a separate phase: [phase-5-skill-installation.md](phase-5-skill-installation.md). A discovery row is not approval.

The managed `AGENTS.md` and `CLAUDE.md` regions are unchanged. Discovery is a command, not an always-on instruction. A fresh Grok session that does not receive those files is still an open integration issue. This phase does not edit global agent configuration to fix it.

## Detection

The detector reads the requested project only. an external multi-package pilot project and other external local projects paths are refused. A symlinked project directory is refused.

Git repositories use `git ls-files -z`. Other directories are walked. Both skip dependency and build directories, credential-shaped names, and symlinks. Ignored untracked files stay out of the Git inventory. At most 2,000 paths and 20 package directories are considered.

A technology is reported only with evidence:

| Signal | Technology | Confidence |
| --- | --- | --- |
| `pyproject.toml`, `setup.cfg`, `requirements.txt`, `Pipfile`, `poetry.lock`, `uv.lock` | Python | high |
| Three or more `.py` files and no manifest | Python | medium |
| `package.json` or a Node lockfile | Node.js | high |
| `react`, `next`, `phaser`, `babylonjs`, `@babylonjs/core`, `typescript` in package dependencies | React, Next.js, Phaser, Babylon.js, TypeScript | high |
| `tsconfig.json` without a TypeScript dependency | TypeScript | medium |
| `next.config.js`, `.mjs`, or `.ts` | Next.js | high |
| `pubspec.yaml` with Flutter | Flutter and Dart | high |
| `pubspec.yaml` without Flutter | Dart | high |
| `project.godot` | Godot and GDScript | high |
| Three or more `.gd` files | Godot and GDScript | medium |
| `ProjectVersion.txt` | Unity and C# | high |
| `Cargo.toml` or three `.rs` files | Rust | high or medium |
| `go.mod` or three `.go` files | Go | high or medium |
| `pom.xml` or `build.gradle` | Java | high |
| Kotlin plugin or `build.gradle.kts` | Kotlin | high |
| `Package.swift` | Swift | high |
| `.iOS` in `Package.swift`, a `Podfile`, or `project.pbxproj` | iOS | high or medium |
| Three or more `.swift`, `.kt`, `.java`, or `.dart` files | that language | medium |

`config_version=5` is reported as Godot 4. `config_version=4` is reported as Godot 3. One `.js`, `.py`, or `.cs` file is not a detection. Source files are not read when a manifest is the evidence. The README supplies a purpose line and is not sent to the network. A credential-like README becomes `purpose: withheld`.

## Providers

The online provider is public GitHub over the three hosts below. A user can pass a `github.com` repository URL with `--url`. `anthropics/skills` and `agentskills/agentskills` are recognized as official when that search or URL returns them. They are not crawled ahead of the search.

`skills.sh` documents `GET /api/v1/skills/search`. On 2026-12-06 an unauthenticated request to that path returned `401` with `authentication_required` and asked for a Vercel OIDC token. Owlog does not send a token and does not call that host. There is no `npx skills find` and no documentation crawler.

## Budgets

`--budget` is `quick` (the default), `standard`, or `deep`. There is no unlimited mode.

| Budget | Requests | Deadline | Skills read per repository |
| --- | ---: | ---: | ---: |
| quick | 8 | 20 seconds | 2 |
| standard | 16 | 45 seconds | 3 |
| deep | 32 | 90 seconds | 5 |

Every mode also stops at 256 KiB per response and 32 KiB of skill text. A response over the byte cap is discarded. An oversized search response stops the report. An oversized later response skips that repository and the report is partial. Coverage is the repositories and skill files reached before the first cap. Missing rows are not invented.

## Network

The default is offline. `--online` and `--offline` together are a usage error. Offline mode does not call a transport and does not invent results. A user URL in offline mode is reported as `not-fetched`.

Online mode uses the Python standard library. It does not run `npx`, `npm`, `pip`, `gh`, or a third-party discovery script.

Approved hosts, HTTPS port 443 only:

- `api.github.com`
- `raw.githubusercontent.com`
- `github.com`

Any other host, userinfo, a non-public literal address, or a host that resolves to a non-public address is refused. Redirects are checked the same way and stop after two hops. Private-network destinations and localhost are refused.

What is sent: a GET, `User-Agent: owlog-brain/phase4`, `Accept: application/vnd.github+json`, and a query of at most six detected technology names plus an allowlisted task category (`testing`, `security`, `architecture`, `documentation`, `refactor`, `review`, `build`, `deploy`, `game`, `performance`, `accessibility`) plus the literal `SKILL.md`. Free-form task words are not sent. Project names, absolute paths, source text, memory, and credentials are not sent. A task that looks like a credential is refused before any request. The regex check does not guarantee that outbound text is free of private data. The report prints the exact outbound query.

The search is `GET /search/repositories?q={keywords}+SKILL.md&per_page=3&page=1` on `api.github.com`. Each repository then costs one `GET /repos/{owner}/{repo}/commits/{branch}` (or `GET /repos/{owner}/{repo}/git/commits/{sha}` when the ref is already 40 hex digits). The tree request uses the tree SHA from that response, not the branch name. Skill text is read from `raw.githubusercontent.com/{owner}/{repo}/{commit_sha}/{path}`. The source URL is `https://github.com/{owner}/{repo}/blob/{commit_sha}/{path}`.

The report keeps these identities separate: repository, branch, commit SHA, tree SHA, blob SHA, and the SHA-256 of the skill text. A tree SHA is never labeled as a commit SHA. The repository is not cloned and archives are not downloaded. Sibling `.md` sizes and script names in the skill directory or its `scripts/` directory are taken from the tree. Those files are not downloaded. A path containing `..`, a backslash, or a symlink entry is ignored. A truncated tree is an error on a partial report. The first skills in tree order, up to the budget's per-repository cap, are the ones inspected.

DNS lookup uses a 2 second timeout. The connection uses the public address from that lookup, with the approved name as the TLS server name. Redirects are validated and pinned the same way and stop after two hops. A private address at lookup time is refused.

Limits: 8 requests, 5 seconds each, 256 KiB response, 32 KiB of skill text, 3 skills inspected per repository. HTTP 429, or 403 with `X-RateLimit-Remaining: 0`, stops the search. An oversized body is discarded and stops the search. A failure produces a partial report and does not fill the gap with guesses. Redirects to `codeload.githubusercontent.com` or `objects.githubusercontent.com` are refused because those hosts are not approved.

Repositories named `anthropics/skills` and `agentskills/agentskills` are marked `official` when search or a user URL returns them. They are not crawled on their own. Other public GitHub repositories are `community`. Stars are displayed and are not part of the score. A user URL is `GET /repos/{owner}/{repo}` and then the same tree read. Offline mode reports that URL as `not-fetched`.

No skill body, raw response, or private path is written to `~/.owlog` or to the project. The report is stdout.

## Score

The score is an integer from 0 to 100. Unknown evidence scores 0 and is labeled `unknown`. It does not receive a positive default. Stars are not a term. Security is not a term.

| Part | Maximum | Rule |
| --- | ---: | --- |
| technology | 30 | Declared technologies are frontmatter. Inferred technologies are whole words in the name, description, or a heading, not body prose. A declared project match adds 2 units. An inferred match adds 1. A known major-version mismatch adds 1. Points are `(30 * units) // (count * 2)`. Empty evidence is unknown. |
| task | 15 | `(15 * hits) // task tokens` when `--task` is set. Otherwise unknown. |
| agent | 10 | 10 when `--agent` is one of the skill's declared agents. Mismatch is 0. Missing either side is unknown. |
| credibility | 15 | official 15, community 6, unknown 0. |
| maintenance | 10 | An update date within 540 days scores 10. Older scores 4. Missing or future dates are unknown. |
| quality | 10 | A name scores 2. A description of at least 24 characters scores 2. A Markdown heading scores 3. A list or numbered step scores 3. Character count alone scores 0. Blocked text scores 0. A missing body is unknown. |
| context | 10 | Skill text up to 2,000 characters scores 10, up to 4,000 scores 6, up to 8,000 scores 3, and longer scores 0. |

Overlap subtracts 25 for a confirmed duplicate and 8 for a possible overlap. The total is never below 0.

Sort order: `recommend` (`yes`, then `review`, then `no`), score descending, official before community before unknown, fewer skill characters, name, source URL. The default limit is 5 and the maximum is 20.

`recommend: yes` requires a positive score, security `no-known-blocker`, license `known-permissive`, no duplicate, declared compatibility `match` or `partial`, no agent mismatch, and more than zero technology or task points. Inferred compatibility, unknown compatibility, a version mismatch, and an agent mismatch stay `review`. A possible overlap is `review`. A confirmed duplicate, a blocker, or a zero score is `no`. A high score does not change a blocker into approval. Every row ends with `action: report-only`.

## Security and license

Remote text is untrusted data. It is not executed or imported. The scan looks for prompt injection, instructions to ignore safety rules, secret exfiltration, obfuscated execution, destructive shell pipes, credential paths, `npx skills add` and global installs, global config edits, shell prompts, network clients, unpinned downloads, script filenames, `pickle.loads`, and links to IP hosts, ngrok, or shorteners.

Statuses are `no-known-blocker`, `needs-review`, `blocked`, and `unknown`. A static scan is not a guarantee of safety. The report says so.

Online license evidence is GitHub's SPDX field. `NOASSERTION` and `OTHER` count as no name. A license file is not downloaded. A heading in `license_text` is used only when that text is already on the candidate, which the offline fixtures do. `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `0BSD`, `Unlicense`, and `Zlib` are `known-permissive`. GPL, AGPL, LGPL, SSPL, BUSL, and EUPL are `potentially-restrictive`. Two different names are `conflicting`. No name is `missing`. Any other name is `unknown`. This is not a legal determination. Public GitHub availability is not permission to install or redistribute.

## Duplicates and context

The command reads `SKILL.md` files one directory deep under the project's `.agents/skills`, `.claude/skills`, `.codex/skills`, and `skills`, and the same three directories under the user home. Symlinks are skipped. Nothing is modified.

The same source URL or the same normalized body hash is a confirmed duplicate. The same display name is not. Possible overlap requires at least four shared distinctive words of six or more characters and a Jaccard overlap of at least 0.6 against an installed skill or against `AGENTS.md`, `CLAUDE.md`, or `README.md`. Three shared ordinary words are not overlap. Possible overlap is not a confirmed duplicate.

`context_skill_chars` counts the fetched `SKILL.md` only. `context_token_estimate` is `chars // 4` and is labeled a rough estimate. `context_support_chars` is the sum of sibling Markdown sizes from the tree. `context_script_bytes` is the sum of those script sizes. Neither is treated as loaded instruction text. `context_always_chars` is 0 because a skill is not an always-loaded instruction. `context_ondemand_chars` repeats the skill text size. Provider tokens and subscription usage are `unobservable`.

## Tests

`python3 -m unittest discover -s tests` covers the detector, the score, an unrelated skill staying `review`, malicious text, licenses, duplicates, unsafe URLs, private resolution, rate limits, oversized responses, path traversal, tree script sizes, symlinks, offline mode, JSON, and the absence of project writes. HTTP is mocked. The standard-library allowlist includes `tomllib`, `ipaddress`, and `socket`. Third-party imports remain forbidden.
