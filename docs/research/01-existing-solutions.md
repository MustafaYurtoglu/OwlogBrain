# 01 — Existing solutions

Research date: 2026-12-05.

## How this list was checked

GitHub metadata is from `GET https://api.github.com/repos/{owner}/{repo}` on 2026-12-05. "Stars" means `stargazers_count`. "Last push" means `pushed_at`, which includes branch updates and is not the same as a release. "License" means the SPDX id GitHub returned. `NOASSERTION` means GitHub could not map the license; it does not mean public domain.

A second call for latest releases was rate-limited after the first few repositories. Release tags are included only where that call succeeded. Missing release tags are recorded as "not retrieved", not guessed.

Claims about behavior come from the project's own docs or README where a link is given. Secondary blog comparisons of Mem0, Zep, Letta, and Cognee published conflicting LongMemEval and star counts through 2026. Those benchmark tables are **not** repeated here as facts.

## Legend

| Call | Meaning |
| --- | --- |
| Adopt | Use as a dependency or as the user's existing tool, within the license |
| Extend | Wrap or configure it; do not fork the product |
| Study | Copy the idea, read the code, do not depend on it in v1 |
| Reject | Wrong fit for the constraints (Docker, RAM, license, or scope) as a core dependency |

"Reject" does not mean the project is bad. It means Owlog Brain should not be built on it.

## Memory and context systems

### Mem0

| | |
| --- | --- |
| Repository | https://github.com/mem0ai/mem0 |
| Docs | https://mem0.ai |
| License | Apache-2.0 |
| Stars | 70,090 |
| Last push | 2026-12-04 |
| Latest release retrieved | `ts-v3.3.1` (Node SDK), published 2026-09-25. The Python library is in the same repo; a separate Python release tag was not retrieved after the rate limit. |
| What it is | A memory layer: extract facts, store them, search them later. Optional graph memory. Hosted platform plus an open library. |
| Hardware | The library can be embedded. The usual self-hosted server path in secondary docs is Postgres plus pgvector, often via Docker. That fails the Docker and 16 GB constraints if treated as required. |
| Agents | Any agent that can call a library or an MCP server. The old `mem0ai/mem0-mcp` repository is archived (660 stars, last push 2026-03-24). Do not use the archived MCP repo. |
| Security | Memory writes are model-generated facts. That is a memory-poisoning path if tool output is stored as truth. Hosted mode sends memory off the machine. |
| Limits | Every durable write that uses an LLM extractor spends tokens in order to save tokens later. No verified integration with Claude Code or Codex session stores. |
| Call | **Study.** Optional later if a measured retrieval test beats FTS5 on Owlog's own fixture. Not the v1 store. |

### Graphiti and Zep

| | |
| --- | --- |
| Graphiti | https://github.com/getzep/graphiti |
| Zep examples | https://github.com/getzep/zep |
| Docs | https://help.getzep.com/graphiti and https://help.getzep.com |
| License | Apache-2.0 on both GitHub records |
| Stars | Graphiti 33,322; Zep repo 5,037 |
| Last push | Graphiti 2026-12-04; Zep repo 2026-12-04 |
| Latest release retrieved | Graphiti `mcp-v1.1.5` on 2026-11-24 |
| What it is | Graphiti is an open temporal knowledge-graph library. Zep is the managed context product built with it. Secondary sources in 2026 say Zep Community Edition is no longer the supported self-host path and that self-hosting means running Graphiti plus a graph database (Neo4j, FalkorDB, Neptune, or similar). That hosting claim is widely repeated and was not re-proven by reading Zep's current deployment guide in this pass. |
| Hardware | A graph server is a poor default on a 16 GB laptop next to an IDE and a coding agent. |
| Security | Graph extraction also trusts an LLM to decide what is true. Bi-temporal edges are a real advantage for "this used to be true" if the extractor is right. |
| Call | **Reject as core. Study the temporal idea.** Markdown records with `valid_from`, `valid_to`, and `supersedes` cover Owlog's decision log without a graph database. |

### Letta and Letta Code

| | |
| --- | --- |
| Letta | https://github.com/letta-ai/letta (25,656 stars, Apache-2.0, last push 2026-10-18) |
| Letta Code | https://github.com/letta-ai/letta-code (3,969 stars, Apache-2.0, last push 2026-12-05, release `v0.34.90` the same day) |
| Docs | https://docs.letta.com/ and https://www.letta.com/agent |
| What it is | Letta came from the MemGPT line: the agent edits its own memory blocks. Letta Code is an active coding harness. Public descriptions of its 2026 memory model say memory lives in a git-backed filesystem the agent edits. That description matches secondary write-ups checked in this pass; the exact on-disk format should be read in-tree before anyone copies it. |
| Agents | Letta Code is itself an agent. It is not a portable memory layer for Claude Code and Codex. |
| Call | **Study the git-backed memory idea. Reject the runtime as a dependency.** Owlog's store should be files git can diff. Owlog should not require users to switch agents. |

### Cognee

| | |
| --- | --- |
| Repository | https://github.com/topoteretes/cognee |
| Docs | https://www.cognee.ai |
| License | Apache-2.0 |
| Stars | 33,854 |
| Last push | 2026-12-04 |
| Latest release retrieved | `v1.6.12` on 2026-12-04, described as storage backends and integration reliability |
| What it is | Graph-oriented memory pipelines. The README describes local-first use and small models. Pipelines still imply an LLM or embedding step to build the graph. |
| Call | **Study later.** Too much pipeline for a first measurable CLI. Revisit only if FTS5 recall fails a labeled test set. |

### Basic Memory

| | |
| --- | --- |
| Repository | https://github.com/basicmachines-co/basic-memory |
| Docs | https://basicmemory.com |
| License | AGPL-3.0 |
| Stars | 4,848 |
| Last push | 2026-12-04 |
| Latest release retrieved | `v1.0.0` on 2026-10-29 |
| What it is | Verified from the default-branch README on 2026-12-05, HEAD `3a7b15366e66a7ded73f0705b28b17293a3ae65a`: local Markdown, a local SQLite index by default, optional Postgres, optional semantic search. MCP tools include read, write, edit, delete, search, and project management. Python 3.12+ and `uv` are the documented local install. No Docker for the SQLite path. Auto-update is on by default for `uv` and Homebrew installs. |
| Why it matters | This is the closest existing product to the recommended Owlog shape: human-readable files, a local index, MCP retrieval. |
| Security and license | AGPL-3.0 can obligate source release when the software is used over a network. Owlog's core should stay a permissive license so it can be embedded in future Owlog Labs tools. Depending on Basic Memory would couple those tools to AGPL. The project was not security-audited here. |
| Call | **Study. Do not vendor.** An individual may run it separately. Owlog's own schema should be informed by it and remain independent. |

### Hindsight

| | |
| --- | --- |
| Repository | https://github.com/hindsightai/hindsight |
| Docs | https://hindsight.ai/oss |
| License | MIT |
| Stars | 65,082 |
| Last push | 2026-12-04 |
| Note | The API request for `vectorize-io/hindsight` resolved to this repository. Secondary reviews describe a one-command Docker install with embedded Postgres. That was not re-read from the current Dockerfile in this pass. |
| Call | **Reject as core** because of the likely server/Docker footprint and because the star count alone is not evidence it fits a laptop memory layer. MIT license makes a later study cheap. |

### Supermemory

| | |
| --- | --- |
| Repository | https://github.com/supermemoryai/supermemory |
| Docs | https://supermemory.ai/docs |
| License | MIT |
| Stars | 32,064 |
| Last push | 2026-12-05 |
| What the README claims | A memory and context engine that can run locally. |
| Call | **Study later.** Not verified against a local no-Docker install in this pass. |

### LangMem

| | |
| --- | --- |
| Repository | https://github.com/langchain-ai/langmem |
| Docs | https://langchain-ai.github.io/langmem/ |
| License | MIT |
| Stars | 1,808 |
| Last push | 2026-11-16 |
| Call | **Reject as core.** It is a library inside the LangChain ecosystem, not a cross-agent store. |

## Coding agents that already do pieces of the job

These are clients Owlog should feed, or codebases to copy an algorithm from. They are not the product.

| Project | URL | License | Stars | Last push | Relevant idea | Call |
| --- | --- | --- | --- | --- | --- | --- |
| OpenAI Codex CLI | https://github.com/openai/codex | Apache-2.0 | 137,403 | 2026-12-05 | `AGENTS.md`, skills, `~/.codex/config.toml` MCP | Extend by writing files it already reads |
| OpenCode | https://github.com/anomalyco/opencode | MIT | 231,200 | 2026-12-05 | Open agent; skills and MCP are files. `sst/opencode` resolves here | Best open benchmark client |
| Gemini CLI | https://github.com/google-gemini/gemini-cli | Apache-2.0 | 109,658 | 2026-12-05 | `GEMINI.md`, skills, MCP in settings | Extend |
| Claude Code | Product docs, not a single public app repo of record in this pass | Proprietary client | — | — | `CLAUDE.md`, auto memory, skills, MCP, tool search | Extend via files and MCP |
| Goose | https://github.com/aaif-goose/goose | Apache-2.0 | 57,329 | 2026-12-04 | AAIF agent. `block/goose` resolves here | Extend; do not fork |
| Cline | https://github.com/cline/cline | Apache-2.0 | 72,079 | 2026-12-05 | IDE/CLI agent with MCP | Extend |
| Continue | https://github.com/continuedev/continue | Apache-2.0 | 36,622 | 2026-12-03 | Open coding agent, local models | Extend for API-level benchmarks |
| Aider | https://github.com/Aider-AI/aider | Apache-2.0 | 50,374 | 2026-05-22 | Repo map: tree-sitter symbols, graph rank, token budget defaulting around 1k ([docs](https://aider.chat/docs/repomap.html)) | **Study the repo map.** Maintenance looks slower than the others |
| OpenHands | https://github.com/OpenHands/OpenHands | MIT | 94,932 | 2026-12-05 | Full software-agent platform. `All-Hands-AI/OpenHands` resolves here | Reject as a dependency; too large |
| Serena | https://github.com/oraios/serena | NOASSERTION | 31,986 | 2026-12-04 | MCP server for symbolic code search and edit via language servers | **Study.** Read the license file before any use. RAM cost of language servers is real |
| Cursor | https://github.com/cursor/cursor | No SPDX from API | 33,380 | 2026-05-12 | The product is the desktop app. This repo is not the source of Cursor's agent | Use the product docs, not this repo |
| VS Code | https://github.com/microsoft/vscode | MIT | 195,424 | 2026-12-05 | Host for Copilot and MCP (`mcp.json`) | Extend through Copilot/VS Code config |

## Standards and package managers

| Project | URL | License | Stars | Last push | Role | Call |
| --- | --- | --- | --- | --- | --- | --- |
| Agent Skills spec | https://github.com/agentskills/agentskills | Apache-2.0 | 27,893 | 2026-11-04 | Format Owlog must emit | **Adopt the format** |
| Anthropic skills catalog | https://github.com/anthropics/skills | No SPDX id returned | 204,638 | 2026-12-04 | Example and official skills | **Study and selectively install after license and content review** |
| OpenAI skills catalog | https://github.com/openai/skills | No root LICENSE. README says each skill has `LICENSE.txt` | Not re-counted (API rate limit) | HEAD `49f948faa9258a0c61caceaf225e179651397431` | README at that commit says the repo is **deprecated** and points to https://github.com/openai/plugins (`981b02c0c44058b595f3b4180002c3ae3c806d40`) | **Do not adopt.** Follow the deprecation notice |
| Vercel skills CLI | https://github.com/vercel-labs/skills | MIT | 42,452 | 2026-12-04 | `npx skills find/add/list/check`. Docs: https://skills.sh and https://vercel.com/docs/agent-resources/skills | **Extend.** Do not reimplement discovery. Node.js 22.20+ is required by the current README |
| AGENTS.md | https://agents.md/ | Open format, AAIF | — | — | Always-on project briefing shared by many agents | **Adopt the file** |

The Agent Skills format was created by Anthropic, published as an open spec in December 2025, and announced as donated to the AAIF on 22 October 2026. The donation and the "70 platforms" figure come from Anthropic's announcement as repeated by secondary coverage. The spec text itself is the normative source: https://agentskills.io/specification.

Vercel has published that skills.sh grew very quickly (one million skills claimed in an August 2026 blog; an earlier Skills Night post cited about 69,000). Treat registry size as a reason to rank and quarantine, not as a reason to auto-install. Install concentration is also a published Vercel finding: a tiny fraction of skills accounts for most installs.

## MCP ecosystem

| Project | URL | License | Stars | Last push | Call |
| --- | --- | --- | --- | --- | --- |
| Reference servers | https://github.com/modelcontextprotocol/servers | NOASSERTION (mixed) | 92,555 | 2026-12-05 | Study. The README says this repo is reference implementations, and discovery belongs on the registry |
| Registry | https://github.com/modelcontextprotocol/registry | NOASSERTION | 7,537 | 2026-12-03 | **Adopt the API** at https://registry.modelcontextprotocol.io |
| Python SDK | https://github.com/modelcontextprotocol/python-sdk | MIT | 25,066 | 2026-12-01 | Adopt when Owlog ships its own small MCP server |
| GitHub MCP server | https://github.com/github/github-mcp-server | MIT | 34,993 | 2026-12-04 | Optional, user-approved, read-only tokens by default |
| Context7 | https://github.com/upstash/context7 | MIT | 65,929 | 2026-12-04 | Optional docs MCP. Network service. Not required for local-first |
| Awesome MCP lists | https://github.com/punkpeye/awesome-mcp-servers (98,836, MIT, push 2026-12-03); https://github.com/wong2/awesome-mcp-servers (4,422, MIT, push 2026-07-13) | MIT | see left | see left | Do not treat either list as a security boundary |
| Snyk Agent Scan | https://github.com/snyk/agent-scan | Apache-2.0 | 3,313 | 2026-12-04 | **Extend as an advisory scanner.** `invariantlabs-ai/mcp-scan` resolves here. A clean scan is not a proof of safety |

Third-party censuses on 2026-12-05 disagreed with each other (one tracker cited about 83,000 official-registry servers; another cited about 205,000 across several registries). Owlog should query the official API and ignore aggregator totals.

## Retrieval building blocks

| Project | URL | License | Stars | Last push | Fit on 16 GB | Call |
| --- | --- | --- | --- | --- | --- | --- |
| sqlite-vec | https://github.com/asg017/sqlite-vec | Apache-2.0 via API; project also documents MIT | 8,296 | 2026-05-18 | Excellent. In-process, no server. Release `v0.1.9` published 2026-03-31. Pre-1.0, so the API can break | **Adopt later**, behind a flag, for semantic recall |
| SQLite FTS5 | Built into SQLite | SQLite blessing / public-domain style | — | — | Excellent | **Adopt in v1** |
| LanceDB | https://github.com/lancedb/lancedb | Apache-2.0 | 12,044 | 2026-12-05 | Embedded, no Docker. Heavier than SQLite. Release `v0.42.1` on 2026-11-30 | Study if sqlite-vec becomes too slow |
| Qdrant | https://github.com/qdrant/qdrant | Apache-2.0 | 35,894 | 2026-12-05 | Server process. Wrong default on a 16 GB laptop | Reject as core |
| tree-sitter | https://github.com/tree-sitter/tree-sitter | MIT | 27,729 | 2026-12-05 | Grammars are the cost, not the library | Study for a future repo map |
| LLMLingua | https://github.com/microsoft/LLMLingua | MIT | 6,955 | 2026-11-30 | Needs a small model on the hot path. Official site claims up to 20x compression with small task loss on their benchmarks, and 3–6x faster compression for LLMLingua-2 ([llmlingua.com](https://llmlingua.com/)) | **Reject on the default path.** See token doc |
| pgvector | https://github.com/pgvector/pgvector | Not retrieved (API rate limit) | Not retrieved | Not retrieved | Needs Postgres | Reject. Note: `supabase/pgvector` is an archived 2-star stub, not this project |

## Obsidian

| | |
| --- | --- |
| Product | https://obsidian.md/ |
| Release list | https://github.com/obsidianmd/obsidian-releases (23,908 stars, last push 2026-12-05, no SPDX on the releases repo) |
| License of the app | Proprietary, free for local personal use |
| Call | **Optional visualization only.** Memory must be plain Markdown. Do not require the app, the URI scheme, or community plugins. |

## Local model runtime

Ollama (https://ollama.com) is the practical optional runtime for embeddings and for benchmark agents that can point at a local OpenAI-compatible API. Its license was not re-fetched in this pass; confirm `ollama/ollama` before redistributing any of it. Owlog should shell out to a user-installed `ollama` binary and keep working when it is absent.

MLX is the right Apple-native alternative when a model must run without a server, and it is a later optimization. Running MLX, Ollama, and a coding agent together on 16 GB is the failure mode to design against.

## Gap Owlog can actually fill

No verified project in this set does all of the following at laptop scale, without Docker, across Claude Code, Codex, Cursor, Grok, Gemini CLI, OpenCode, Copilot, and Windsurf:

- one Markdown memory model with project and global scope
- a token budget on what gets injected
- projection into each agent's real instruction and MCP files
- a quarantine installer that refuses to treat registry popularity as trust
- a benchmark log that leaves unknown metrics unknown

That gap is narrow on purpose. The surrounding problems already have maintainers.
