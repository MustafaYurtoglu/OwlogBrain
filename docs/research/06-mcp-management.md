# 06 — MCP discovery and management

Research date: 2026-12-05.

## Recommendation

Treat MCP servers as **optional, pinned, per-project capabilities**. Discover them through the official registry API. Install them only after inspection and approval. Do not run a local MCP gateway in v1.

Owlog's own server, added in a later phase, should expose a few memory tools. It should not proxy the rest of the internet.

## What exists today

| Piece | URL | What was verified |
| --- | --- | --- |
| Specification and ecosystem | https://modelcontextprotocol.io | The protocol agents already speak |
| Official registry API | https://registry.modelcontextprotocol.io and the API doc https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/official-registry-api.md | Production base URL, `GET /v0.1/servers`, `updated_since`, and versioned detail routes. OpenAPI at https://registry.modelcontextprotocol.io/openapi.yaml |
| Registry source | https://github.com/modelcontextprotocol/registry | 7,537 stars, last push 2026-12-03, license SPDX `NOASSERTION` |
| Reference servers | https://github.com/modelcontextprotocol/servers | 92,555 stars, last push 2026-12-05. README states this repository is for reference servers, and discovery belongs on the registry |
| Python SDK | https://github.com/modelcontextprotocol/python-sdk | MIT, 25,066 stars, last push 2026-12-01. Use this when Owlog implements its server |
| Community lists | Glama, mcp.so, Smithery, PulseMCP, awesome-lists | Real directories. Their totals disagreed on 2026-12-05. Not a trust boundary |
| Advisory scanner | https://github.com/snyk/agent-scan | Apache-2.0, 3,313 stars, last push 2026-12-04. The old Invariant `mcp-scan` repository name redirects here. Invariant's 2025-04-11 post introduced scanning for tool poisoning and rug pulls: https://invariantlabs.ai/blog/introducing-mcp-scan |

A registry entry means a publisher uploaded metadata. It does not mean the server is safe, maintained, or fit for a 16 GB laptop.

## Client configuration Owlog must be able to render

Rendering is a dry-run until the user accepts a write. Schemas differ. Owlog should keep one internal record and print each client's file.

| Client | Config of record | Transports documented |
| --- | --- | --- |
| Claude Code | `~/.claude.json`, project `.mcp.json` | stdio, HTTP |
| Claude Desktop | Desktop config JSON (confirm filename on the installed app) | stdio, remote |
| Codex | `~/.codex/config.toml` `[mcp_servers.*]`, project `.codex/config.toml` | stdio, HTTP. https://developers.openai.com/codex/mcp |
| Cursor | `.cursor/mcp.json`, `~/.cursor/mcp.json` | stdio, HTTP. https://docs.cursor.com/en/context/mcp |
| Gemini CLI | `mcpServers` in `.gemini/settings.json` | stdio, HTTP |
| OpenCode | `mcp` in `opencode.json` via `opencode mcp add` | local stdio, remote HTTP |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | stdio, Streamable HTTP, SSE. 100-tool cap. https://docs.windsurf.com/windsurf/cascade/mcp |
| Copilot CLI | Copilot MCP config, plus built-in GitHub server | stdio and remote, per GitHub docs |
| Grok Build | `~/.grok/config.toml` and `.grok/config.toml` via `grok mcp add` | stdio and HTTP. https://docs.x.ai/build/features/mcp-servers |
| VS Code | `.vscode/mcp.json` uses a `servers` key; Copilot CLI migration notes remap that to `mcpServers` | Editor-specific |

Do not aim to hot-reload every client. Most of them read MCP config at session start. Owlog's job ends at "the file is correct and the user knows to restart the session".

## Discovery flow

`owlog mcp suggest` (no install):

1. Start from the project profile built for skills (language, framework, whether the repo uses GitHub, whether tests are local).
2. Query the official registry for those terms. Store the raw JSON response next to the report so the recommendation can be audited.
3. Drop servers that are deprecated in the registry payload when the payload says so.
4. Prefer `stdio` servers pinned to a commit over hosted HTTP endpoints. An HTTP endpoint is a network dependency and a data-leaving path.
5. For each survivor, record: name, publisher, declared package or repo, license, and whether the package manifest contains lifecycle scripts.
6. Rank for the **task**, not for GitHub stars. A filesystem server rooted at `/` ranks as high risk even if it is famous. The official filesystem reference server is useful only with an explicit root of the project directory.
7. Print a report. Clone into quarantine only on `owlog mcp inspect <id>`.

Hosted documentation servers such as Context7 (https://github.com/upstash/context7, MIT, 65,929 stars) are legitimate and optional. They are not local-first. The report should label them `network`.

## Inspection before approval

For a git-backed server, `inspect` does all of the following without launching the server:

- Clone at a resolved commit SHA, not a floating branch, into `~/.owlog/quarantine/mcp/<sha>/`.
- Record license files and the SPDX string if present.
- List dependencies from `package.json`, `pyproject.toml`, or `go.mod`.
- Flag `postinstall`, `preinstall`, `prepare`, setup.py execution, and binary downloads.
- Flag reads of credential paths and use of raw sockets in a simple source scan.
- Extract tool names and descriptions from source if they are statically declared. Many servers build tools dynamically; the scan then says "descriptions not statically visible".
- Optionally run `snyk agent-scan` or its predecessor CLI if the user has already installed it. Absence of the scanner is not a failure. A clean result is not a pass. The security doc defines the policy.

Owlog does not execute the server during suggest or inspect. Execution happens only in an explicit `owlog mcp run --once` that the user starts, with the filesystem root limited to the quarantine directory, after approval to *test*. Approval to test is not approval to add the server to Claude, Codex, or Cursor.

## Install, update, rollback

Internal record:

```json
{
  "id": "local.owlog/memory",
  "commit": "<sha>",
  "content_sha256": "<hash of the launched files>",
  "command": ["python3", "-m", "owlog.mcp"],
  "args_policy": "project-root-only",
  "clients": ["codex", "claude-code"],
  "previous_commit": null
}
```

- Install writes the client config from this record and keeps a copy of the previous config file beside it (`.bak.<timestamp>`).
- Update fetches the new SHA, repeats inspect, and swaps only after approval. If tool descriptions change, the report says so in the first screen. Description changes are the rug-pull signal Invariant named in April 2025.
- Rollback restores the previous config backup and the previous SHA. It does not delete the quarantine copy, so the diff remains explainable.

Package managers (`npx`, `uvx`, `pip`) are convenient and dangerous because a floating version can change the code after approval. The default install command for third-party servers is a pinned commit checked out on disk, run from that directory. `npx -y some-package@latest` is rejected by the renderer unless the user overrides it in the approval prompt.

## Dynamic tool discovery and tokens

This is the question that decides whether a gateway is worth building.

| Client behavior | Does an Owlog gateway reduce tokens? |
| --- | --- |
| Client already defers tool schemas (current Claude Code tool search, by Anthropic's docs and by independent 2026 measurements cited in the token doc) | Usually no. The client already withholds schemas. A gateway adds a process and an extra hop |
| Client inlines every connected tool (older clients, some IDE builds, Windsurf up to its 100-tool cap) | Yes, **if** the gateway replaces N schemas with one search schema and the follow-up call is cheaper than keeping N schemas on every turn. The whole-task measurement can be much smaller than the first-turn measurement, as in the 65-tool Claude capture cited in the token doc |
| Client has a hard cap (Windsurf 100) | A gateway can keep the client under the cap. That is a functionality win, not automatically a token win |

V1 decision: **do not build a dynamic MCP proxy.** Enable few servers. Re-measure when a supported client shows large inlined schemas in its own context report. A proxy is also a confused-deputy risk: every tool call flows through Owlog, and a bug there is a bug in every tool.

Anthropic's Tool Search figure (about 85% fewer tool-definition tokens in their multi-server illustration) is a vendor result for a client feature. Owlog should turn that feature on where the client already has it (`ENABLE_TOOL_SEARCH` and the API deferral flags), not reimplement it.

## Servers worth considering later

Not defaults. Each still needs the inspect path.

| Server | Why it comes up | Constraint |
| --- | --- | --- |
| Official filesystem | Agents without a good built-in file tool | Root must be the project. Redundant for Claude Code, Codex, and Cursor, which already edit files. Adding it there mostly adds tokens |
| Official fetch | Web pages for agents that cannot browse | Network. Content is untrusted input |
| GitHub official MCP | Issues and pull requests | Token scope. Invariant's May 2025 demonstration showed a public issue instructing an agent to leak private repos through a broad token. Use read-only, and do not combine with "read all my repos" |
| Owlog memory | `recall`, `remember`, `supersede`, `status` | First-party. Still must not accept untrusted text as `trust: confirmed` |
| Serena | Symbol-level code tools | RAM, license `NOASSERTION`, overlaps the agent's own search |
| Context7 or a vendor docs MCP | Current library docs | Network, and a skill with a URL may be enough |

The reference memory servers in the MCP ecosystem are not a substitute for Owlog's scoped Markdown store. They can be studied. They should not become a second source of truth.

## Config drift

Agents will also be edited by hand in their own UIs. `owlog mcp status` should read the known config files and report:

- servers present in the client but not in Owlog's record
- servers in the record missing from the client
- commands whose arguments differ from the pinned SHA

It should not silently rewrite a file a person changed. The fix is a diff and an explicit `apply`.

## Open questions

- Whether Grok Build in this environment already imports Claude or Cursor MCP configs. Secondary Grok write-ups claim compatibility imports. The xAI MCP page fetched for this research documents `config.toml` and `grok mcp add`, not an automatic import. Confirm with `grok mcp list` at implementation time rather than writing a sync tool that double-registers servers.
- Copilot's built-in GitHub server plus a second GitHub server is a duplicate-tool problem. The suggest report should flag two servers that both expose repository search.
- Remote OAuth servers store credentials in the client. Owlog must not copy those credential files into the project or into memory.
