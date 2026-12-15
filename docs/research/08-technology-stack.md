# 08 — Technology stack, hardware, and architectures

Research date: 2026-12-05.

## Recommended stack

| Layer | Choice | Why |
| --- | --- | --- |
| Core CLI | Python 3 standard library | Already installed. `sqlite3` includes FTS5 on macOS. No compiler, no Docker, no service |
| Memory | Markdown + one SQLite file per scope | Readable, backup by copy, rebuildable index |
| Search | SQLite FTS5 | Stops being useful only when paraphrases matter, which is a measured later step |
| Vectors, later | `sqlite-vec` (https://github.com/asg017/sqlite-vec, v0.1.9, pre-1.0) | In-process. Same file family. No Qdrant |
| Embeddings, later | Ollama `nomic-embed-text`, on demand, user-installed | Stays off the paid API. MLX is the fallback if a resident Ollama server is unwanted |
| Skill install wrapper | Optional `npx skills` from https://github.com/vercel-labs/skills | Exists, MIT, understands agent paths. Requires Node 22.20+ |
| MCP SDK, when the server exists | https://github.com/modelcontextprotocol/python-sdk (MIT) | One extra dependency, added in the phase that needs it, not in the memory MVP |
| Scanner, optional | https://github.com/snyk/agent-scan | Advisory. Not a required install |
| Config formats | Write JSON and TOML. Read them with the stdlib (`tomllib` on Python 3.11+) | Agents already split along those two formats |
| Tests | `unittest` in the stdlib | No pytest requirement for v1 |
| Packaging | A single repo the user runs with `python3 -m owlog` | A pip install can wait until the CLI is stable |

Node remains a **host tool** for the skills CLI and for whatever MCP servers the user approves. It is not the language of the core. That avoids two package ecosystems for the hot path.

Confirm on the implementation machine, without installing anything new: `python3 --version` (need 3.11+ for `tomllib`), `node --version` (need 22.20+ only for `npx skills`), and that `import sqlite3` can create an FTS5 table.

## Explicit rejects for the core

| Technology | Reason |
| --- | --- |
| Docker | Not installed, and not allowed as a requirement |
| Postgres, Neo4j, Qdrant, FalkorDB | Extra servers and RAM |
| Mem0, Graphiti, Cognee, Hindsight as the store | Heavier than the problem. Study notes are in the solutions doc |
| Obsidian | Optional viewer. Proprietary |
| Electron or a desktop shell | No measured benefit yet |
| LLMLingua on the request path | Does not hook subscription agents; costs RAM |
| A always-on menu-bar daemon | Wakes the CPU for a tool that only needs to run when an agent asks |

## Hardware suitability: MacBook Air M3, 16 GB

Unified memory is shared by the GPU and the CPU. A coding session already holds:

- macOS
- an IDE (Cursor, VS Code, or Windsurf) or a terminal agent
- a browser
- the model provider's local helper, if any

That combination commonly leaves a few gigabytes, not ten. Owlog's core (Python plus SQLite) is on the order of tens of megabytes and should be invisible next to the IDE.

| Workload | Suitability | Guidance |
| --- | --- | --- |
| Markdown vault of decisions, thousands of small files | Comfortable | Default |
| FTS5 over that vault | Comfortable | Default |
| sqlite-vec exact search over those same records, 768-d float32 | Comfortable. A few thousand vectors are megabytes, not gigabytes | Later |
| Embedding queries with a small model | Acceptable if the model is loaded for the query and unloaded | Optional |
| Resident 7B coding model **and** a browser **and** an IDE **and** a vector server | Poor. Swap and thermal throttling | Do not design this as the default benchmark |
| Indexing an entire large repo including dependencies | Disk and RAM spike, and it rarely saves tokens | Exclude `node_modules`, `dist`, `.git`, virtualenvs |
| Neo4j or Qdrant beside the IDE | Unjustified | Out |

Storage: the private memory store for many projects should stay far below a gigabyte if embeddings of whole codebases are excluded. The implementation should print store size in `owlog status` so growth is visible.

CPU: FTS5 queries on this corpus are trivial. The CPU risk is an embedding model or a language server, which is why both are optional.

Battery: no background poller in v1. Update checks run when the user invokes them.

## Three architectures

### A — Minimal, existing tools only

What it is:

- Hand-written `AGENTS.md` and `CLAUDE.md`.
- Skills installed by the user with `npx skills` or `gh skill`.
- MCP servers added in each agent's own UI.
- Notes in a folder the user points agents at.
- Obsidian if the user wants it.

| Criterion | Assessment |
| --- | --- |
| Development complexity | Lowest. Documentation and templates |
| Token efficiency | Good if the person stays disciplined. Collapses when files grow |
| Memory reliability | Weak. No schema, no trust label, no dedup, easy to commit secrets |
| Cross-agent compatibility | Partial. Shared `AGENTS.md` and `.agents/skills` cover several agents and miss the others |
| Security | Whatever the user happens to do. No quarantine |
| Maintenance | Low, until each agent diverges |
| Extensibility | Poor. No place to hang a benchmark |
| Performance and RAM | Best possible, because there is no extra process |
| Operating cost | Zero |
| 16 GB fit | Excellent |
| When to choose | As the behavior of phase 0, and as the fallback if the CLI is not worth it |

### B — Modular local CLI (recommended)

What it is:

- Python CLI, Markdown, SQLite FTS5.
- Generated stubs and symlinks.
- Report-only skill and MCP discovery.
- Quarantine and an audit log.
- A few-tool MCP server only after recall from the shell is proven useful.
- Optional sqlite-vec later.

| Criterion | Assessment |
| --- | --- |
| Development complexity | Moderate. One engineer can reach a measurable CLI without a platform |
| Token efficiency | The best *available* leverage: small stubs, budgeted recall, few tools. Still depends on the agent calling recall |
| Memory reliability | Strong for a personal system: files, trust labels, private git, rebuildable index |
| Cross-agent compatibility | Adapters are the fragile part, and they are isolated from the store |
| Security | Real controls for install and scope. Residual risk of any approved program remains |
| Maintenance | Adapter paths will break and need version pins. The store will not |
| Extensibility | New agents are new renderers. New memory types are schema fields |
| Performance | Interactive. No daemon |
| RAM | Tens of MB plus the user's agent |
| Storage | Small |
| Operating cost | Zero if no paid API is called. Local embeddings are free of API fees and cost electricity |
| 16 GB fit | Excellent |
| When to choose | Now |

### C — Standalone AI infrastructure platform

What it is:

- A resident service, knowledge graph, embedding pipeline, MCP gateway, skill generator, model router, desktop app, and multi-machine sync.
- Likely Mem0 or Graphiti or Cognee plus Qdrant or Neo4j, plus a local model always on.

| Criterion | Assessment |
| --- | --- |
| Development complexity | High, and most of it duplicates active open-source projects |
| Token efficiency | Unclear. More machinery often adds context (more tool schemas, more retrieved prose) |
| Memory reliability | Potentially higher on temporal queries, only if extraction quality is high |
| Cross-agent compatibility | No better than B, because clients still have their own loaders |
| Security | Larger attack surface: a daemon, a graph writer, a network updater |
| Maintenance | A second product to staff |
| Extensibility | High, and unused |
| Performance | Worse on a laptop: more processes, more RAM, more fan |
| RAM | Competes with the agent. Bad fit for 16 GB if a graph server and a model are resident |
| Storage | Larger |
| Operating cost | Creeps up if extraction calls a paid model. The project rule is no mandatory paid API, so extraction would have to be local, which brings the RAM problem back |
| 16 GB fit | Poor as a default |
| When to choose | Only after B's benchmark shows a specific gap (for example, FTS5 cannot find paraphrased decisions that a vector index can) |

## Why B rather than a blend that starts at C

The failure mode for this kind of project is building the platform before a single controlled task shows a smaller prompt or a faster resume. Architecture A cannot enforce a budget or a trust label. Architecture C spends the 16 GB and the calendar on components the solutions survey already maintains. B is the smallest system that can still be measured.

Popularity was not the selection rule. Mem0 (70,090 stars) and Hindsight (65,082 stars) are more famous than a stdlib script. They are the wrong default runtime for this machine and this security model.

## Diagram

```mermaid
flowchart TB
  subgraph disk [Local disk]
    Global["~/.owlog/memory Markdown"]
    Project["project memory Markdown"]
    Lib["~/.owlog/library pinned skills"]
    Quar["~/.owlog/quarantine"]
    DB["SQLite FTS5 index"]
    Audit["audit.jsonl"]
  end

  subgraph cli [owlog CLI Python stdlib]
    Remember[remember and supersede]
    Recall["recall with token budget"]
    Analyze[manifest analyzer]
    Suggest[skill and MCP reports]
    Render[config renderers]
  end

  subgraph agents [Existing agents]
    Shared["AGENTS.md and .agents/skills"]
    Claude["CLAUDE.md and .claude"]
    Others["Cursor Gemini OpenCode Windsurf Copilot Grok"]
    Mcp["Optional later: 4-tool memory MCP"]
  end

  Global --> Remember
  Project --> Remember
  Remember --> DB
  Remember --> Audit
  DB --> Recall
  Analyze --> Suggest
  Suggest --> Quar
  Quar --> Lib
  Lib --> Render
  Recall --> Shared
  Render --> Shared
  Render --> Claude
  Render --> Others
  Lib --> Mcp
  Mcp --> agents
```

The agents do not share a context window. They share files the CLI wrote, and later a small MCP server if the shell-based recall is too clumsy.

## Operating cost

The recommended stack has no required subscription. Agents the user already pays for stay as they are. Optional network MCPs and optional hosted embeddings are off. If a benchmark uses a metered API, that cost belongs to the benchmark, not to the product, and the log should show it.

## Dependency policy

- Stdlib first.
- One third-party Python package at a time, each with a reason that names the phase.
- No package with a `postinstall` that fetches binaries, unless the user approved that MCP server.
- Lock hashes for any future Python or npm dependency of Owlog itself.
- Do not vendor AGPL projects (Basic Memory) into this tree.
