# 05 — Automatic skill discovery

Research date: 2026-12-05.

## Recommendation

Do not build a skill registry. Build a **project analyzer and an approval workflow** around tools that already exist.

| Job | Existing tool | Owlog's job |
| --- | --- | --- |
| Format | Agent Skills spec, https://agentskills.io/specification | Emit valid `SKILL.md` folders and refuse invalid ones |
| Search | `npx skills find`, https://skills.sh , `gh skill search` | Turn a project profile into a small set of queries |
| Install onto many agents | `npx skills add` (MIT, https://github.com/vercel-labs/skills) and `gh skill install` | Wrap them so nothing runs until quarantine and approval |
| Official content | https://github.com/anthropics/skills , https://github.com/openai/skills | Allowlist after a human looks at the license file. GitHub returned no SPDX id for either repo on 2026-12-05 |
| Update checks | `npx skills check` | Apply updates only as pinned SHA promotions |

`npx skills` requires Node.js 22.20 or newer, according to the README at commit `71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862`. This machine has Node v25.6.1, so the version check passes. The CLI was not executed. Its README says telemetry is on unless `DISABLE_TELEMETRY=1` or `DO_NOT_TRACK=1`. `gh skill` is documented by GitHub (https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) and the `gh` binary is not installed here, so it is not available. Owlog's own core stays on the Python standard library so a skills search is not required to use memory.

## What a skill is

A directory:

```text
skill-name/
  SKILL.md          # required YAML frontmatter + Markdown
  scripts/          # optional executables
  references/       # optional docs, loaded on demand
  assets/           # optional templates
```

Required frontmatter: `name` (1–64 chars, lowercase, hyphens, matches the directory in the spec) and `description` (1–1024 chars, says what it does and when to use it). Optional fields include `license`, `compatibility`, `metadata`, and experimental `allowed-tools`. Clients differ on which optional fields they accept. Claude uploads have been reported to reject unknown frontmatter keys. Owlog-generated skills should stick to the required fields plus `license`.

The description is the trigger. A vague description never fires. A description that says "use this for every task" defeats progressive disclosure. Owlog's ranker should penalize descriptions that claim universal scope.

## Where skills are loaded

The full path table is in [02-agent-compatibility.md](02-agent-compatibility.md). The Vercel CLI documents per-agent destinations in https://github.com/vercel-labs/skills/blob/main/docs/agents.md (fetched as raw Markdown in this pass). Notable rows:

| Agent | Project path | Global path |
| --- | --- | --- |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex, Cline, and several others in that table | `.agents/skills/` | `~/.agents/skills/` |
| Cursor | `.cursor/skills/` and `.agents/skills/` | `~/.cursor/skills/` and `~/.agents/skills/` |
| Gemini CLI | `.gemini/skills/` and `.agents/skills/` | user equivalents |
| GitHub Copilot | `.github/skills/` | `~/.copilot/skills/` |
| OpenCode | `.opencode/skills/` plus compatibility paths | `~/.config/opencode/skills/` plus compatibility paths |
| Windsurf | `.windsurf/skills/` | `~/.codeium/windsurf/skills/` |
| Goose | `.goose/skills/` | `~/.config/goose/skills/` |

Owlog's library holds the canonical copy. Agent directories receive symlinks. A skill is "loaded for the task" by the agent, not by Owlog injecting the body. Owlog's control is which symlinks exist.

Cursor, Claude, Gemini, and Windsurf already perform dynamic skill selection from descriptions. Owlog does not need a second selector inside those products. It needs to avoid advertising irrelevant skills.

## Discovery pipeline

The pipeline is a command, `owlog skills suggest`, that does not install.

1. **Profile the project.** Read, do not execute:
   - `package.json`, lockfiles (names and versions only)
   - `pyproject.toml`, `requirements.txt`, `Pipfile`
   - `go.mod`, `Cargo.toml`, `pom.xml`, `build.gradle`, `Package.swift`
   - `Dockerfile` only as text (Docker is not required to *read* the file)
   - framework fingerprints: next, react, vue, fastapi, django, express, and similar, from dependencies
   - test and lint scripts from the manifest
   - presence of `AGENTS.md`, `CLAUDE.md`, `.github/workflows`
   - Owlog memory decisions tagged `stack`
2. **Infer tasks, not a persona.** Examples: "TypeScript library, vitest, changes to public types need a release note"; "Python package, pytest". The output is a list of capability gaps relative to skills already linked.
3. **Search.** Run `npx skills find <query>` and, when `gh` is authenticated, `gh skill search`. Optionally query GitHub code search for `filename:SKILL.md` plus the framework name. Record the query and the URL. Do not clone yet.
4. **Fetch metadata only.** For each candidate, retrieve the `SKILL.md` frontmatter and the file list. Do not run scripts. Prefer `git clone --depth 1` into the quarantine directory only when the user asks to inspect one candidate, and pin the commit after clone.
5. **Score.** See the rubric below.
6. **Report.** A Markdown report in the project session folder: rank, why, license, whether `scripts/` exists, overlap with installed skills, and the exact approve command.
7. **Install only with approval.** Low-risk auto-install is allowed solely for the narrow policy in the security doc: Markdown-only, allowlisted source, permissive license, no overlap, user opt-in via `owlog config set skills.auto_install_low_risk true`. The default is **off**.

## Ranking rubric

Scores are for ordering a report. They are not a security proof.

| Signal | Positive | Negative |
| --- | --- | --- |
| Relevance | Dependency names appear in the description or in references | Generic "helps you code" |
| Source | `anthropics/`, `openai/`, `google-gemini/`, `modelcontextprotocol/`, `vercel-labs/` after license check | Random new account, typosquat of a known skill |
| Maintenance | Commit in the last 180 days, and the skill is in a repo that is not archived | Archived repo, or SKILL.md older than the framework major version it claims to support |
| License | MIT, Apache-2.0, BSD | No license, AGPL if Owlog would redistribute, custom non-commercial |
| Surface | `SKILL.md` plus `references/` only | `scripts/`, `package.json` with `preinstall`/`postinstall`, binary downloads, `curl \| sh` |
| Overlap | Adds a workflow the project does not have | Cosine-similar or FTS-similar to an installed description above a threshold chosen in the benchmark |
| Specificity | Description names the task and the trigger | Description says to ignore other instructions, or to always apply |
| Compatibility | `compatibility` field matches macOS and a local toolchain, or is absent | Requires Docker, a paid API, or an OS Owlog does not run |

Overlap detection in v1 is lexical: normalized description tokens and title tokens in FTS5. Embedding similarity is optional later. Two skills with the same `name` are duplicates regardless of score. Agent loaders already define precedence (Claude: enterprise over user over project is the reported rule; OpenCode's docs describe a different order). Owlog should not install a second skill with the same name into two tiers.

## Quality evaluation Owlog can actually do

| Check | Automatic? | Limit |
| --- | --- | --- |
| Spec validation of frontmatter | Yes | Does not judge whether the advice is correct |
| Dependency version match | Partially | A React 19 skill can fail to say "19" |
| Script static scan | Yes, as a heuristic | Obfuscation and indirect execution get through. See security doc |
| License presence | Yes | SPDX headers can be wrong |
| Stars and install counts | Yes, as a display field | Vercel has said install counts are highly concentrated and skills.sh counts installs via CLI telemetry. Popularity is not safety |
| "Does this skill make the agent better on this repo?" | No | Only the benchmark, on a fixture, after approval |

## Official and community catalogs

| Source | Role |
| --- | --- |
| https://agentskills.io/specification | Normative format |
| https://github.com/agentskills/agentskills | Spec and reference library. Apache-2.0. 27,893 stars. Last push 2026-11-04 |
| https://github.com/anthropics/skills | Largest official-looking catalog found (204,638 stars, push 2026-12-04). License field empty in the API. Read `LICENSE` before copying |
| https://github.com/openai/skills | Codex catalog (29,329 stars, push 2026-10-28). Same license caveat |
| https://skills.sh | Directory fed by `npx skills` install telemetry, per Vercel's own docs. Not a curated security list |
| https://github.blog/changelog/2026-04-16-manage-agent-skills-with-github-cli | `gh skill` for search, install, and publish across hosts |
| https://vercel.com/blog/state-of-agent-skills | Vercel's own numbers on registry growth and install concentration. Treat as vendor statistics |
| Agent Plugins 1.0 | Packages skills and MCP together for Copilot, VS Code, and others. https://github.blog/changelog/2026-08-12-agent-plugins-1-0-in-vs-code-copilot-cli-and-the-copilot-app | Another install path to quarantine, not a reason to auto-enable plugins |

No existing open-source project found in this pass is a trustworthy **automatic** installer that also does Owlog's threat model. The CLIs install what the user names. That is the right boundary. "Automatic discovery" should mean automatic *shortlisting*.

## Custom skills

Generate a skill only when `suggest` returns nothing above a relevance threshold and the user asks for a workflow that is local to the repo (release steps, test commands, review checklist).

The generator writes a draft into the quarantine folder with:

- instructions taken from the repo's own README and scripts, quoted, not invented
- no `scripts/` unless the user adds one later
- `source: generated` in Owlog's library metadata
- a prompt to the user to edit the draft

It does not call a paid API. If a local model is used to draft prose, the draft is untrusted until the user saves it. A bad generated skill is as dangerous as a downloaded one, because the agent will follow it.

## Updates and rollback

- Record `source_url`, `commit_sha`, `content_sha256`, `installed_at`, and `previous_sha` in `~/.owlog/library/index.json`.
- `owlog skills check` compares the pinned SHA to the remote default branch and prints a diffstat of `SKILL.md` and any script files. It does not fast-forward.
- Promoting an update copies the new SHA into quarantine, reruns static checks, and requires approval if the diff touches `scripts/` or adds network or credential language.
- Rollback points the symlink at `previous_sha` and reloads nothing else. Agents pick up the file on the next session.

## Dynamic loading

Owlog does not intercept the model's skill choice. The levers are:

- link a skill only into projects whose profile matches it
- unlink it when the profile stops matching (the manifest no longer depends on that framework), after showing the user
- keep global skills limited to Owlog's own helper (`owlog-recall`) and user-approved cross-project procedures

A later first-party `owlog-recall` skill may tell an agent when to run `owlog recall`. Phase 1 does not install it. The Phase 1 stub is a short marked region in `AGENTS.md` and `CLAUDE.md`, specified in [phase-1-mvp.md](../specifications/phase-1-mvp.md). Skill installation stays report-only until [ADR-003](../architecture/ADR-003-security-boundaries.md).

## Cross-agent compatibility rules for authors

- Use only spec fields in frontmatter.
- Put agent-specific notes in `references/codex.md` rather than a second skill.
- Do not require `allowed-tools` for the skill to make sense.
- Do not instruct the agent to read `~/.ssh`, `~/.aws`, `.env`, or MCP config files.
- Relative paths only, rooted at the skill directory.

## Suggested skills for building Owlog Brain itself

These are **candidates to review after approval**, not install instructions for this research task. Nothing was installed.

| Candidate | Why | Caution |
| --- | --- | --- |
| A skill-creator or skill-authoring skill inside https://github.com/anthropics/skills | Teaches the spec Owlog must emit. Confirm the path in the repo before use | Read it. Official origin is not a blank check |
| An MCP server authoring skill in that same catalog, if present | Useful when Owlog writes its tiny MCP server | Same |
| `npx skills find` results for "sqlite", "mcp security", and "python cli" | May find checklists | Quarantine. Expect low-quality duplicates |
| First-party `owlog-recall` and `owlog-benchmark` | Written in this repo, no network | Keep them short |

Do not start Owlog Brain's own development by installing the top of the skills.sh leaderboard. Vercel's concentration data says a few skills dominate installs. That is a marketing result, not a relevance result for a local memory tool.

## Acceptance picture

`owlog skills suggest` on a fixture React repo and a fixture Python repo returns a ranked report, clones nothing, and names the overlap and script risk of each row. A later, separate command installs one approved Markdown-only skill as a symlink and can roll it back to the previous SHA.
