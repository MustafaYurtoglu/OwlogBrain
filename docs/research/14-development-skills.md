# 14 — Development skills for Owlog Brain

Validation date: 2026-12-05. No skill was installed. No `npx` command was run.

## Recommendation

Install nothing before Phase 1. The smallest useful set is one document and zero new skills.

| Keep | Why |
| --- | --- |
| The Agent Skills specification, as a document | Owlog must emit valid `SKILL.md` later. Reading the spec adds no agent context |
| Skills already on the machine | Removing `find-skills` or Codex's `.system` skills was not requested and would edit global agent state |

Do not add a Python skill, a SQLite skill, a generic architecture skill, a documentation skill, or a security skill for Phase 1. Those jobs are specified in [phase-1-mvp.md](../specifications/phase-1-mvp.md) and [ADR-003-security-boundaries.md](../architecture/ADR-003-security-boundaries.md). A broad skill would sit in the always-on description list and would not know Owlog's threat model.

Search of the public catalogs did not produce a small, current, permissively licensed skill whose body is the Phase 1 CLI. The skills that matched the topic list were either too broad, executable, Claude-specific, or already duplicated locally.

## Skills considered

Token estimates use `characters / 4` and are labeled estimates. They are not model tokenizer counts.

### 1. Agent Skills specification

| | |
| --- | --- |
| Name | Agent Skills specification (not a skill package) |
| Source | https://agentskills.io/specification and https://github.com/agentskills/agentskills |
| Commit | `83021e2be457a9b6679148719c1f6074f0ad975e` |
| License | Apache-2.0 header in `LICENSE` at that commit |
| Supported agents | Any client that implements the spec. Not itself loaded as a skill |
| Relevance | Normative format for a later `owlog-recall` skill |
| Security | Documentation. No install step |
| Context overhead | Zero until someone pastes it into a prompt |
| Installation | None |
| Recommendation | **Use as the reference. Do not install.** |

### 2. find-skills (already installed)

| | |
| --- | --- |
| Name | `find-skills` |
| Source on disk | `~/.agents/skills/find-skills/SKILL.md` |
| Upstream | The file describes `npx skills` and https://skills.sh/. It matches the Vercel skills CLI workflow. The installed copy was not diffed against a pinned upstream commit in this pass |
| License | Not declared in the frontmatter that was read. Do not assume MIT |
| Supported agents | Anything that loads `~/.agents/skills`. Codex's documented global path is `$HOME/.agents/skills` |
| Relevance | Discovery helper for later skill reports |
| Security findings | No `scripts/` directory. The body tells the agent to run `npx skills add … -g -y`, which skips the confirmation prompt. It also treats install counts and stars as quality. That conflicts with Owlog's approval policy. The upstream CLI phones home unless telemetry is disabled |
| Context overhead | Description line is 316 characters, about 80 tokens estimated, on every turn in agents that list global skills. Body is 5,456 characters, about 1,400 tokens estimated, only when the skill is opened |
| Installation | Already present. Do not install a second copy |
| Recommendation | **Leave in place. Do not follow its `-y` install step. Do not treat it as Owlog's discovery policy.** |

### 3. Anthropic skill-creator

| | |
| --- | --- |
| Name | `skill-creator` |
| Source | https://github.com/anthropics/skills/blob/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/skill-creator/SKILL.md |
| Commit | `c82f95bc9d46711013adb11f692bcd915f559ce0` |
| License | Apache-2.0 in `skills/skill-creator/LICENSE.txt` at that commit. The repository root `LICENSE` returned HTTP 404, so this grant is for this skill, not a proof about every other folder |
| Supported agents | Written for Claude. It tells the agent to spawn subagents, run `python -m scripts…`, start a local HTML viewer, and, for description tuning, call the `claude` CLI. Codex already has its own `.system/skill-creator` |
| Relevance | Useful when Owlog eventually authors a skill. Harmful as a Phase 1 always-available skill because it argues for "pushy" descriptions, which fight a small context budget |
| Security findings | The tree contains `scripts/`, `eval-viewer/`, and `agents/`. Those are executable instructions, not prose. The fetched body tells the agent to run Python modules and open files under `~/Downloads`. It was not statically scanned line by line. Apache-2.0 does not make the scripts safe to run unattended |
| Context overhead | Description is one sentence of roughly 300 characters, about 80 tokens estimated, whenever the skill is advertised. The fetched body was truncated at about 33,000 characters in the research tool, so the full body is at least that large: on the order of 8,000 tokens estimated when triggered |
| Installation | Not installed. Would be a quarantine candidate only after Phase 1 exists |
| Recommendation | **Do not install.** Read the format section later if a skill is being written. Ignore the eval-viewer and description-optimizer loop for Owlog |

### 4. Codex bundled skill-creator and skill-installer

| | |
| --- | --- |
| Name | `skill-creator`, `skill-installer` under `~/.codex/skills/.system/` |
| Source | Shipped with Codex CLI 0.174.0. Not a separate URL pinned by this audit |
| Commit | Not a git checkout Owlog controls |
| License | Not read, to avoid treating vendor skill trees as something to copy |
| Supported agents | Codex |
| Relevance | Codex can already create and install skills. Duplicating Anthropic's skill-creator into `~/.agents/skills` would put two creators in front of Codex |
| Security | Vendor code. Owlog must not modify `.system` |
| Context overhead | Already paid by Codex. Not measured from outside |
| Installation | Already present |
| Recommendation | **Use inside Codex if a skill is authored later. Do not copy it into other agents during Phase 1** |

### 5. openai/skills catalog

| | |
| --- | --- |
| Name | Repository, not one skill |
| Source | https://github.com/openai/skills at `49f948faa9258a0c61caceaf225e179651397431` |
| License | No root `LICENSE`. README says each skill directory has `LICENSE.txt` |
| Supported agents | Historically Codex. README now says the repo is deprecated |
| Relevance | None for Phase 1. Successor named by the README: https://github.com/openai/plugins at `981b02c0c44058b595f3b4180002c3ae3c806d40`, plus https://developers.openai.com/codex/plugins/build |
| Security | A deprecated catalog is a bad pin target |
| Context overhead | Not applicable |
| Recommendation | **Reject as a source of skills to install** |

### 6. Basic Memory skills

| | |
| --- | --- |
| Name | `memory-*` skills in that repo, plus the Claude Code plugin |
| Source | https://github.com/basicmachines-co/basic-memory at `3a7b15366e66a7ded73f0705b28b17293a3ae65a` |
| License | AGPL-3.0 for the project |
| Supported agents | README lists Claude, Codex, Cursor, VS Code, and others, through its own MCP server |
| Relevance | Overlaps Owlog's product. Installing it would create a second memory writer |
| Security | AGPL, auto-update by default, many write-capable MCP tools, optional model download |
| Context overhead | Not measured. The tool list alone is larger than Owlog's planned four tools |
| Recommendation | **Do not install** |

### Topics with no recommended package

CLI design, Python, SQLite FTS5, Markdown, context budgeting, supply-chain review, prompt-injection resistance, unittest, and the benchmark are specified in this repository. A skills.sh leaderboard entry for "testing" or "security" would be a general essay plus an unknown script directory. That fails the "smallest set" rule. When a specific gap shows up in implementation, search with telemetry disabled and stop at a report.

## Future install rule

Still report-only until the controls in [ADR-003-security-boundaries.md](../architecture/ADR-003-security-boundaries.md) exist. A later approval, if it happens, is for one pinned commit, with `DISABLE_TELEMETRY=1`, without `-y`, and without a global symlink until the diff has been read.
