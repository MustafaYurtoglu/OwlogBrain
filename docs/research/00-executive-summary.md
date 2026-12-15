# 00 — Executive summary

Research date: 2026-12-05. Workspace: Owlog Brain. No application code was written and nothing was installed.

Validation on the same date is in [12-validation-report.md](12-validation-report.md). Where that report and this summary disagree, the validation report wins. Two corrections that matter here: `openai/skills` is deprecated by its own README, and `gh skill` is documented but the `gh` binary is not installed on this machine.

Internet access worked. Repository metadata below comes from the GitHub REST API on that date unless a source says otherwise. Star counts are interest signals, not quality scores. Several 2026 blog posts disagree with each other on benchmark percentages; those percentages are not used as decision criteria.

## Decision

Build Owlog Brain as a **local command-line layer** that sits beside existing AI coding agents. Do not build a new agent, a hosted memory platform, or a desktop application first.

The highest practical value is:

1. A scoped Markdown memory store the user can read, diff, and back up.
2. A SQLite FTS5 index so an agent can retrieve a small slice instead of rereading everything.
3. Very short, generated instruction stubs for the files agents already load.
4. A report-only skill and MCP finder, with quarantine and explicit approval before anything from the network is installed.
5. A benchmark harness that records only metrics the chosen agent actually exposes.

Recommended architecture: **B, modular and small**. Details are in [08-technology-stack.md](08-technology-stack.md). Architectures A and C remain useful as the phase-0 floor and the phase-later ceiling.

## Why this shape

Coding agents already overlap on four open surfaces:

- `AGENTS.md`, stewarded by the Agentic AI Foundation ([agents.md](https://agents.md/)).
- Agent Skills, a `SKILL.md` folder format ([agentskills.io/specification](https://agentskills.io/specification), [agentskills/agentskills](https://github.com/agentskills/agentskills)).
- MCP, with an official registry API at `https://registry.modelcontextprotocol.io` ([registry API](https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/official-registry-api.md)).
- Per-agent config files for rules, skills, and MCP. The paths differ. The idea does not.

They do **not** share a memory database, a token ledger, or a skill installer. Closed subscription products do not expose their prompt builder. A tool that assumes it can rewrite Claude Code's or Codex's internal prompt will fail.

The techniques that can reduce context in those products are the ones the products already honor:

- Keep always-on files short. Claude's own memory guidance treats `CLAUDE.md` as the always-loaded briefing and skills as on-demand instructions.
- Prefer skills over pasted procedures. The spec loads `name` and `description` first and the body later.
- Enable fewer MCP servers. Tool definitions are input tokens. Anthropic's Tool Search Tool is documented to defer definitions that would otherwise sit in context ([advanced tool use](https://www.anthropic.com/research/advanced-tool-use), [Claude tool search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool)). Windsurf documents a hard cap of 100 tools ([Cascade MCP](https://docs.windsurf.com/windsurf/cascade/mcp)).
- Give the agent a retrieval command that returns a bounded result, instead of injecting the whole vault every session.

Techniques that need direct API control, and therefore do not automatically help a subscription agent, include LLMLingua-style prompt compression, provider prompt-cache breakpoints, and model routing inside the provider request. They remain relevant for OpenCode, Continue, Cline, Aider, Goose, or any path that calls Ollama or an API key the user controls.

Prompt caching and "cached tokens" are not the same thing as a lower subscription cap. Cached tokens still occupy the context window. On metered APIs they can cost less. Subscription products often limit messages, time, or an unpublished usage pool. Owlog Brain must not claim subscription-limit savings unless a named product exposes a counter and a controlled run moves that counter.

## Obsidian

Obsidian should be an **optional viewer**, not a dependency.

The app at [obsidian.md](https://obsidian.md/) is proprietary. The useful property is ordinary Markdown on disk. Owlog's memory files should stay valid Obsidian vault files so a person can open them, link them, and graph them. The CLI must work when Obsidian is not installed. Community plugins are a separate supply chain and stay out of the core.

## What to reuse

| Need | Reuse | Do not rebuild |
| --- | --- | --- |
| Skill format | Agent Skills spec | A private skill format |
| Skill search and install | [`vercel-labs/skills`](https://github.com/vercel-labs/skills) (`npx skills`) and [`gh skill`](https://github.blog/changelog/2026-04-16-manage-agent-skills-with-github-cli) | A second registry |
| Skill packs | [`anthropics/skills`](https://github.com/anthropics/skills), [`openai/skills`](https://github.com/openai/skills) after license review | Official content |
| MCP catalog | Official registry API | A scraped mega-catalog |
| Reference servers | [`modelcontextprotocol/servers`](https://github.com/modelcontextprotocol/servers) | Filesystem, fetch, and memory servers |
| Symbol context | Study Aider's repo map ([docs](https://aider.chat/docs/repomap.html)) and Serena ([oraios/serena](https://github.com/oraios/serena)) | A full language-server IDE |
| Advisory scanning | [`snyk/agent-scan`](https://github.com/snyk/agent-scan) (GitHub resolves the old Invariant `mcp-scan` name here) | A claim that a scan means "safe" |
| Local embeddings, later | Ollama or MLX, on demand | Qdrant, Neo4j, or Postgres as a requirement |
| Markdown memory ideas | Study Basic Memory ([basicmachines-co/basic-memory](https://github.com/basicmachines-co/basic-memory), AGPL-3.0) | Linking that code into Owlog's core |

Mem0, Graphiti, Letta, Cognee, Supermemory, and Hindsight are real, active projects. They solve agent memory with more machinery than this machine and this threat model should take on in v1. Comparison and the adopt/study/reject call for each are in [01-existing-solutions.md](01-existing-solutions.md).

## What has to be written by Owlog Labs

- The scope model: global preferences, project memory, session notes, and the rule that project secrets do not become global memory.
- The Markdown schema, retention, deduplication, and trust labels.
- Projection of a **small** instruction stub into each agent's real config path.
- A project analyzer that reads manifests and emits skill and MCP *candidates*.
- Quarantine, hash pinning, approval, audit, and rollback.
- The benchmark harness and its refusal to invent unobservable metrics.

## Hardware fit

A MacBook Air M3 with 16 GB can run the recommended core easily. SQLite and a few Markdown trees are negligible next to an IDE, a browser, and one coding agent.

It should not also keep Neo4j, Qdrant, Postgres, a 7B compressor, and a local coding model resident. Optional embeddings should be a small model started on demand (Ollama `nomic-embed-text` is the usual local choice) and stopped afterward. See [08-technology-stack.md](08-technology-stack.md).

## First 10 implementation tasks

These are the tasks to approve. They are specified again, with acceptance criteria, in [10-roadmap.md](10-roadmap.md).

1. Freeze the threat model and the memory directory layout.
2. Specify the Markdown schema: types, scope, source, trust, timestamps, supersedes.
3. Implement `owlog init`, `remember`, `recall`, and `status` with the Python standard library and SQLite FTS5.
4. Add a token budget to `recall` and log the size of every injection.
5. Generate a short `AGENTS.md` / `CLAUDE.md` stub that points at `owlog recall` and does not paste the vault.
6. Build the benchmark fixture and the measurement log before adding more features.
7. Implement a read-only project analyzer for `package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, and similar manifests.
8. Implement skill *search reports* through existing CLIs, with no install.
9. Implement MCP *dry-run* config rendering for each supported agent, with no write until a later approved command.
10. Implement quarantine: clone by commit, record the hash, refuse lifecycle scripts, and require approval before a skill or server becomes visible to an agent.

## Explicit non-goals for the MVP

- Desktop app
- Docker
- Paid APIs
- Automatic install from arbitrary GitHub repositories
- Parsing private agent transcripts by default
- A knowledge graph
- LLMLingua on the default path
- Obsidian plugins
- A universal TLS proxy that tries to see every agent's traffic

## How to read the rest

Start with [02-agent-compatibility.md](02-agent-compatibility.md) for integration limits, [04-token-optimization.md](04-token-optimization.md) before believing a savings idea, and [07-security.md](07-security.md) before any installer work. [11-sources.md](11-sources.md) separates primary documents from secondary write-ups.
