# Phase 7 — MCP discovery and read-only configuration preview

Status: Implemented locally. Not committed. No MCP server was installed or started. No client configuration was written.
Date: 2026-12-09.

Phase 6.1 remains the lifecycle checkpoint. This phase adds registry discovery and a configuration preview. It does not add an Owlog MCP server. That server still waits on a new ADR.

## Registry contract that was read

Official documents fetched on 2026-12-09:

- https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/official-registry-api.md
- https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/generic-registry-api.md
- https://raw.githubusercontent.com/modelcontextprotocol/registry/main/docs/reference/api/openapi.yaml

Production origin: `https://registry.modelcontextprotocol.io`. The discovery path prefix is `/v0.1`. A read-only `GET /v0.1/version` during this phase returned JSON `version` `1.8.23`, `git_commit` `73003361b3a36d960020df645fd29076bb9e2ba4`, and `build_time` `2026-12-06T14:37:22Z`. That service version is not the API path version.

List: `GET /v0.1/servers`. Query parameters used by Owlog are `search`, `version=latest`, `limit`, and an opaque `cursor`. The official document says `search` must be at least three characters, results are ordered by name then version string, and `version=latest` is required to avoid treating an older version as current. `metadata.nextCursor` continues the same filters. Owlog follows at most one extra page and at most three searches.

Detail: `GET /v0.1/servers/{url-encoded-name}/versions/latest`.

Fields Owlog reads when present: `server.name`, `description`, `version`, `repository.url`, `packages[]` (`registryType`, `identifier`, `version`, `runtimeHint`, `transport.type`, `environmentVariables[].name`, `isRequired`, `isSecret`), `remotes[]` (`type`, `url`), and `_meta["io.modelcontextprotocol.registry/official"]` (`status`, `isLatest`, `publishedAt`, `updatedAt`). License text was not in the sampled server object. Owlog labels license `unknown`. Tool counts are not in that object. Owlog labels tool count and token overhead `unknown`.

GET requests in the fetched document do not require authentication. Publishing and status edits do. Owlog does not call those routes.

A bounded `GET /v0.1/servers?search=filesystem&version=latest&limit=1` returned one server object. The first hit was `com.pulsemcp/remote-filesystem` version `0.1.5`, with `status` `active` and `isLatest` `true`. The first search hit is not treated as the best or the official server.

## What the command does

Offline is the default. Offline mode makes no network call and does not invent registry rows.

Online mode sends only allowlisted task and stack tokens of at least three characters to `registry.modelcontextprotocol.io`. It does not send the project path, source, memory, or the raw task sentence. Language names such as `python` are not search terms by themselves. The HTTP client is the Phase 4 pinned GET. The registry host is allowlisted only for MCP commands.

Ranking uses technology and task overlap, an official namespace, a repository URL, a pinned package version, active `isLatest` status, remote transport, declared credentials, and whether a built-in agent tool or `gh` already covers the task. Popularity is not an input. A score below 4, a deprecated or non-latest row, a malicious-description pattern, a private URL, or a package runner (`npx`, `npm`, `uvx`, `uv`, `pip`, `docker`, `dnx`) is not recommended. A recommendation is not approval.

`diff` prints a preview for a public `https` remote URL. It does not copy a package runner into the preview. It does not write `.grok/config.toml`, `.codex/config.toml`, `.mcp.json`, or any global file. There is no apply command.

`status` lists server names from the documented project file and the documented global file. It does not print configuration values. `OWLOG_MCP_USER_HOME` redirects those global reads for tests. It does not grant a write.

## Agent files this phase will preview

| Agent | Support | Project file | Global file | Evidence |
| --- | --- | --- | --- | --- |
| Grok 1.0.106 | declared | `.grok/config.toml` `[mcp_servers.<name>]` | `~/.grok/config.toml` | Installed guides `07-mcp-servers.md` and `26-config-reference.md` |
| Codex CLI 0.174.0 | declared | `.codex/config.toml` | `~/.codex/config.toml` | https://developers.openai.com/codex/mcp on 2026-12-09. STDIO uses `command` and `args`. HTTP uses `url`. |
| Claude Code 2.1.121 | declared | `.mcp.json` `mcpServers` | `~/.claude.json` | https://code.claude.com/docs/en/mcp on 2026-12-09. Project scope is `.mcp.json`. User scope is `~/.claude.json`. |
| Codex Desktop | unsupported | none | none | ChatGPT.app is installed. This phase did not launch it and did not confirm that the installed app reads the CLI file. |

Cursor, Windsurf, Gemini CLI, OpenCode, and Copilot are not preview targets. Grok's documented compatibility imports are not a reason for Owlog to write those files.

## Security

Registry JSON is untrusted data. Registry presence is not a security endorsement. Owlog does not execute text from a description, a runtime hint, or a package identifier. It does not run `npx`, `uvx`, `pip`, `npm`, or Docker. It does not download a package. Private, localhost, `.local`, and non-global literal addresses are dropped from previews. A remote URL is also dropped when it contains userinfo, a query string, a fragment, a quote, or a newline, so a credential cannot ride in those parts. Server names that are not a single configuration key are not interpolated. Secret-looking values are replaced with `<redacted>` or omitted. Environment names are printed. Environment values are not.

`diff` is a preview. Its `recommendation` field is `not a recommendation` and `approved` is false, including when `suggest` would have listed the same server. The rendered TOML starts with a preview-only comment. The rendered Claude JSON includes `owlog_preview`. Neither text is approval to write the file.

## Measurements

Provider token use is `unobservable`. A character count divided by 4 is not a saving. Local fields on `suggest` are `elapsed_ms`, `max_rss_bytes`, `response_bytes`, `requests`, and the rendered character count. `max_rss_bytes` is the process maximum resident set size, not a delta.

## Not in this phase

No Owlog MCP server. No install. No apply. No change to global agent configuration. an external multi-package pilot project and other external local projects stay out of scope. Phase 8 benchmarks were not started.
