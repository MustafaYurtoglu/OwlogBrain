# 02 — AI application compatibility

Research date: 2026-12-05.

## Integration classes

| Class | What Owlog can do | What Owlog cannot do |
| --- | --- | --- |
| Native instructions | Read and write the Markdown file the agent loads every session | Change how the agent ranks or truncates that file |
| Skills | Drop a `SKILL.md` folder on a path the agent scans | Force the agent to select it, or stop it selecting a bad one |
| MCP | Add a stdio or HTTP server to the agent's config | Control whether the client sends every tool schema every turn |
| Filesystem | Leave files in the project or in a known home directory | See files the agent does not choose to read |
| API | Build the prompt, when Owlog or an open agent is the client of Ollama or a user-held API key | See prompts inside a subscription client |
| None | Document the gap | Pretend a connector exists |

Token usage, cached-token usage, and reasoning-token usage are **per product**. A local tool cannot read them unless that product writes them to a log, a UI, or an API response the user can access. This matrix does not assume any closed client exports its prompt.

Paths change. The implementation phase must confirm each path against the installed version and record the version in the benchmark log.

## Shared files worth standardizing on

| File | Who loads it without extra configuration | Notes |
| --- | --- | --- |
| `AGENTS.md` at repo root, plus nested files | Codex, Cursor, and others listed by https://agents.md/. Claude Code loads it when `CLAUDE.md` is absent, according to secondary 2026 write-ups; the safe verified pattern is a one-line `@AGENTS.md` import inside `CLAUDE.md` or the product's project-instruction setting | Keep this file short. It is always-on for the agents that read it |
| `.agents/skills/<name>/SKILL.md` | Codex, Cursor, OpenCode, Copilot CLI, Gemini CLI (as an alias), and the Vercel skills CLI's shared target | Best default install path for a skill that should travel with the repo |
| Agent-specific skill folders | See the matrix | Use these when the shared path is not on that agent's search list |
| MCP config | Different file per agent | Owlog should render config and let the user approve the write |

Skill behavior that the spec guarantees (https://agentskills.io/specification): a directory, a `SKILL.md` with YAML frontmatter, required `name` and `description`, optional `scripts/`, `references/`, `assets/`. Progressive disclosure (description first, body on demand) is how current clients describe skills. It is an ecosystem convention documented by Claude, Cursor, Gemini CLI, and Windsurf. It is only as real as each client's loader.

## Compatibility matrix

Status key: **Verified** means an official doc or the project's own repository doc was used. **Reported** means a credible secondary doc, not re-checked in the installed app. **Unknown** means this pass did not find a stable interface.

| Application | Instructions | Skills | MCP | Local memory Owlog can share | Token telemetry Owlog can rely on | Integration class |
| --- | --- | --- | --- | --- | --- | --- |
| OpenAI Codex CLI | **Verified.** `~/.codex/AGENTS.md` (or `AGENTS.override.md`), then repo `AGENTS.md`, then nested files. https://developers.openai.com/codex/guides/agents-md | **Verified.** Global `$HOME/.agents/skills`, repo `.agents/skills`, per OpenAI customization docs. Older guides also mention `.codex/skills`; treat that as compatibility, and confirm on the installed CLI | **Verified.** `~/.codex/config.toml` and project `.codex/config.toml` for trusted repos. `codex mcp add`. CLI and IDE extension share this config. https://developers.openai.com/codex/mcp | Filesystem plus MCP. No access to Codex's internal context builder | **Unknown** as a stable machine-readable ledger. Do not assume session files stay stable | Native + skills + MCP + filesystem |
| OpenAI Codex IDE extension | Same Codex config as the CLI (**verified** in the MCP doc) | Same skill paths as the CLI, if the extension build matches current docs | Same `config.toml` | Same as CLI | Same gap | Same as CLI |
| OpenAI Codex Desktop | **Reported**, not verified against an OpenAI page in this pass. Third-party guides claim the desktop Codex surface shares `~/.codex/config.toml`. Confirm before relying on it | Reported to follow Codex | Reported to follow Codex | Same caveat | Unknown | Filesystem if the share is confirmed; otherwise unknown |
| Claude Code | **Verified.** Managed `CLAUDE.md`, `./CLAUDE.md` or `./.claude/CLAUDE.md`, `~/.claude/CLAUDE.md`, imports via `@path`, parent-directory walk. https://docs.claude.com/en/docs/claude-code/memory | **Verified** by Claude docs and the skills spec clients. Project `.claude/skills/`, user `~/.claude/skills/` | **Verified.** User config is commonly `~/.claude.json`; project `.mcp.json`. Tool search can defer tool schemas. https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool | `CLAUDE.md` is Owlog's injection point. Claude also has its own auto memory under the project memory directory. Secondary docs describe a `MEMORY.md` index with a size cap (about 200 lines or 25 KB). That cap was **not** in the official excerpt fetched here. Treat auto memory as Claude's store, not Owlog's | `/context` shows a breakdown inside the product. That is a manual or scripted observation point, not an API Owlog owns. Subscription usage is a separate Anthropic counter | Native + skills + MCP + filesystem. No API control of the prompt on a subscription login |
| Claude Desktop | **Reported.** Projects and custom instructions exist. They are not the same files as Claude Code's `CLAUDE.md` | **Reported.** Anthropic's skills materials say the Claude apps can use skills. The on-disk path for the desktop app was not verified | **Verified class:** Claude Desktop is a documented MCP client (`claude_desktop_config.json` in older docs; the current filename must be confirmed on the installed build) | No access to Claude.ai cloud memory or to the desktop app's private conversation store unless an official export exists | No local token ledger found | MCP + limited filesystem. Cloud chat memory is **not** integrable |
| Claude.ai (web) | Custom project instructions in the cloud UI | Skills can be uploaded in the product | Connectors / remote MCP where the plan allows | Not local-first. Do not build a scraper | Account usage UI only | Not a target for the local MVP |
| ChatGPT (web and the consumer desktop chat) | Custom instructions and memory are account features on OpenAI's servers | No verified local `SKILL.md` loader for ordinary ChatGPT chat | Connectors exist for some plans. They are not a local stdio MCP manager Owlog can silently own | No supported read/write of ChatGPT Memory into a local vault | Usage UI where the plan shows it | **Cannot currently integrate** the chat memory. Do not automate the ChatGPT UI |
| ChatGPT projects / file uploads | A person can upload Markdown | Not the Agent Skills loader | Depends on connectors | Manual filesystem export only | No | Manual only. Out of MVP scope |
| Grok / Grok Build | **Verified enough to design against, confirm in the installed CLI.** Current xAI docs describe `grok mcp` and `~/.grok/config.toml`, with project scope in `.grok/config.toml`. https://docs.x.ai/build/features/mcp-servers (the x.ai URL redirects here). This research session's own Grok Build environment loads skills and MCP | **Reported by Grok docs and by this product's behavior:** `.grok/skills/`, `~/.grok/skills/`, and compatibility with `.agents`, `.claude`, and `.cursor` skill trees. Confirm with `grok inspect` during implementation | **Verified** in the MCP doc above: stdio and HTTP, `grok mcp add`, `grok mcp list`, `grok mcp doctor` | Some Grok builds document a cross-session memory store under `~/.grok/memory/`, off unless enabled. Owlog should not write into that private store. Owlog should expose its own files and, if wanted, one MCP server | The product can show usage in its own UI. There is no documented external ledger for Owlog to scrape | Native + skills + MCP + filesystem |
| Cursor | **Verified.** Project rules in `.cursor/rules` (`.mdc`), user rules, and `AGENTS.md`. https://cursor.com/docs/context/rules | **Verified.** `.agents/skills/`, `.cursor/skills/`, `~/.cursor/skills/`, `~/.agents/skills/`, plus compatibility reads of `.claude/skills/` and `.codex/skills/`. https://cursor.com/docs/context/skills | **Verified.** `.cursor/mcp.json` and `~/.cursor/mcp.json`. https://docs.cursor.com/en/context/mcp | Rules and `AGENTS.md`. Cursor does not give Owlog its chat database | The app has usage displays on paid plans. Not a stable local API | Native + skills + MCP + filesystem |
| Gemini CLI | **Verified in repo docs.** Default context file is `GEMINI.md`. `AGENTS.md` can be added through `context.fileName` in settings. Skills docs: https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md | **Verified in those docs.** `.gemini/skills/` and `.agents/skills/` for workspace and user, with `.agents/skills/` winning on name conflicts inside a tier | **Verified class.** `mcpServers` in Gemini settings JSON (`.gemini/settings.json`) | Files only, plus MCP | Depends on whether the session is API-key metered or a Google subscription. The CLI may print usage; do not assume a stable schema | Native + skills + MCP + filesystem |
| Antigravity CLI | **Reported.** Secondary docs say some free and Google One Gemini CLI users were moved to Antigravity CLI on 2026-06-18, with skills under `.agents/skills/` and MCP under `.agents/mcp_config.json`. The `google-gemini/gemini-cli` repo was still pushed on 2026-12-05 | Reported | Reported | Files | Unknown | Confirm the binary the user actually runs before writing adapters. Not a second MVP target |
| OpenCode | **Verified in project docs.** Instructions via config; skills from `.opencode/skills/`, `.claude/skills/`, `.agents/skills/`, and the user equivalents `~/.config/opencode/skills`, `~/.claude/skills`, `~/.agents/skills`. https://open-code.ai/en/docs/skills | Same | **Verified class.** `opencode mcp add` and `mcp` entries in `opencode.json`. Local and remote transports | Files plus MCP. Because OpenCode can call Ollama or another endpoint the user controls, this is the first place **API-level** token logs are realistic | Provider usage object when the endpoint returns one | Native + skills + MCP + filesystem + API |
| Windsurf (Cascade) | **Verified.** Rules under `.windsurf/rules/` and a global rules file. Docs also describe Memories, distinct from Rules and Skills. https://docs.windsurf.com/windsurf/cascade/memories (Chinese mirror used where the English page was the one indexed) | **Verified.** `.windsurf/skills/<name>/SKILL.md` and `~/.codeium/windsurf/skills/`. https://docs.windsurf.com/windsurf/cascade/skills | **Verified.** `~/.codeium/windsurf/mcp_config.json`, stdio, HTTP, SSE. Documented limit: 100 tools enabled at once. https://docs.windsurf.com/windsurf/cascade/mcp | Windsurf Memories are Cascade's store. Owlog should write rules/skills, not scrape Memories | Not available as a local API | Native + skills + MCP + filesystem |
| GitHub Copilot CLI | **Partial.** Copilot CLI uses agents, skills, and MCP. A dedicated always-on `AGENTS.md` loader was not the thing the official CLI skill doc centered. Repository instructions still matter where the IDE side reads them | **Verified.** Official skill doc: https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills. Locations repeated by current CLI reference include `.github/skills/`, `.agents/skills/`, `.claude/skills/`, and `~/.copilot/skills` or `~/.agents/skills` | **Verified.** Built-in GitHub MCP, plus user servers. Config migration notes mention `.mcp.json` and `~/.copilot/mcp-config.json` | Files and MCP | Copilot subscription usage is a GitHub account feature, not a local ledger | Skills + MCP + filesystem. **Requires a Copilot subscription.** Owlog itself must not require one |
| GitHub Copilot in VS Code and the Copilot app | Repository custom instructions, `.github/copilot-instructions.md` and related instruction files on the IDE side (confirm current filenames in VS Code docs at implementation time) | Skills and Agent Plugins 1.0 are documented across VS Code, Copilot CLI, and the Copilot app. https://github.blog/changelog/2026-08-12-agent-plugins-1-0-in-vs-code-copilot-cli-and-the-copilot-app | MCP in VS Code (`mcp.json`) and in Copilot settings | Same limit | Account usage | Same as CLI, plus IDE instruction files |
| Ollama | Not an agent | A model can be told to read a skill if a client loads it | Not an MCP client by itself. It can host a model behind an MCP server or behind OpenCode | Full prompt control **if Owlog is the caller** | The HTTP response reports token counts when the API includes them | API runtime. Optional. Not a coding UI |
| Other local agents (Goose, Cline, Continue, Aider) | Goose, Cline, and Continue follow the skills/MCP wave; Aider is primarily a repo-map plus chat files agent and was last pushed 2026-05-22 | Vercel skills CLI lists many of them, including Goose and Cline paths in its agents table | All four can use tools; MCP support is strongest in Goose, Cline, Continue, and newer OpenCode | Files. Aider's repo map is its own context system | **API-level**, because these tools call a configured model endpoint | Extend for benchmarks. Do not make any of them a required runtime |

## Applications that cannot be integrated for memory today

| Application | Why |
| --- | --- |
| ChatGPT consumer memory | Memory lives in OpenAI's account backend. There is no supported local API to read or write those memories into a project vault. |
| Claude.ai cloud memory and chat history | Same constraint. Claude Desktop's local MCP config does not reveal the web product's memory. |
| Cursor cloud agent transcripts, unless the user exports them | Local rules are integrable. The hosted transcript store is not. |
| Any agent's hidden chain-of-thought | Not exposed, and not an appropriate integration target. |
| Subscription usage quotas for Codex, Claude, Cursor, Copilot, Windsurf, and Grok | Each vendor may show a meter. None of them offers a common local API. Owlog can record a meter only when a human or a documented CLI command prints it. |

## Practical adapter order

Implement writers in this order, because the paths are the most standard and the overlap is the largest:

1. `AGENTS.md` stub and `.agents/skills/` (Codex, Cursor, OpenCode, Copilot, Gemini alias).
2. `CLAUDE.md` import of that stub, plus `.claude/skills/` only if a symlink is required.
3. `.cursor/rules` only for rules that must be glob-scoped. Do not duplicate the whole stub into always-on `.mdc` files.
4. MCP fragments: `.mcp.json` / Claude, `~/.codex/config.toml`, `.cursor/mcp.json`, `.gemini/settings.json`, OpenCode `opencode.json`, Windsurf `mcp_config.json`, Grok `config.toml`, Copilot MCP config.
5. Grok and Windsurf native skill directories if step 1 is not picked up by `grok inspect` or Windsurf's skill list.

One skill body should exist once, in a local Owlog library, and be linked into the agent folders. Copying the body into five trees guarantees drift.

## Cross-agent memory sharing that is real

Sharing works by **shared files and a shared MCP server**, not by a shared context window.

- A fact saved as Markdown can be recalled by any agent willing to read the file or call the MCP tool.
- A fact that exists only inside Claude's auto memory, Cursor's chat, or ChatGPT's memory feature is not shared.
- A global preference such as "use pnpm" belongs in a short global instruction file per agent, generated from one Owlog record, not in five hand-edited copies.
- A project decision belongs in the project memory directory and, when the team should see it, in git. Secrets stay out of git and out of global memory.

## What "provider-independent" excludes

Owlog can be independent of any one model vendor. It cannot be independent of each client's loader. Every adapter is a compatibility shim with a version pin in the benchmark log. When a client changes a path, that shim fails closed: it stops writing an obsolete path and reports the mismatch.
