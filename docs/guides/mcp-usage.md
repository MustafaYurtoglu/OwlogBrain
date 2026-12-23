# MCP discovery

Phase 7 reports servers and previews configuration. It does not install a server, start a server, or write a client file. Offline is the default.

```text
/path/to/OwlogBrain/bin/owlog mcp suggest --path /path/to/project
/path/to/OwlogBrain/bin/owlog mcp suggest --path /path/to/project --task "query postgres" --agent grok
/path/to/OwlogBrain/bin/owlog mcp suggest --path /path/to/project --task "query postgres" --online
/path/to/OwlogBrain/bin/owlog mcp inspect --server io.github.example/name
/path/to/OwlogBrain/bin/owlog mcp inspect --server io.github.example/name --online
/path/to/OwlogBrain/bin/owlog mcp status --path /path/to/project --agent grok
/path/to/OwlogBrain/bin/owlog mcp diff --path /path/to/project --agent grok --server io.github.example/name
```

Add `--json` for one JSON object. `--online` and `--offline` together are an error. Omit `--online` and no registry request is made.

`suggest` sends only short allowlisted words such as `postgres`. It does not send the project path or the whole task sentence. A language name alone does not produce a recommendation. Filesystem and browser tasks for Grok and Google Antigravity, and filesystem tasks for Codex CLI, Claude Code, and Gemini CLI, prefer the agent's existing tools. `gh` on `PATH` covers a GitHub task the same way. The report says `recommendation: none` in those cases.

`inspect` without `--online` says the record was not fetched. It does not fill the gap with a guessed server.

`status` prints server names only for `grok`, `codex`, `claude`, `antigravity` (`.agents/mcp_config.json` and `~/.gemini/config/mcp_config.json`), and `gemini` (`.gemini/settings.json` and `~/.gemini/settings.json`). Raw environment values and credentials in config files are never returned. `codex-desktop` is unsupported.

`diff` prints the project path it would edit, the proposed name, the transport, the pinned registry version, environment variable names, and a preview. The preview is not a recommendation. Its `approved` field is false. A URL with userinfo, a query, or a fragment is omitted. For a public HTTPS remote, Grok and Codex get a `[mcp_servers.<name>]` block with `url`; Claude gets a `.mcp.json` `mcpServers` object with `type` `http`; Antigravity gets a Streamable HTTP `mcpServers` JSON preview with `url`; Gemini CLI gets a `mcpServers` JSON preview with `httpUrl` (folder trust may be required). A package runner such as `npx` is named in a warning and is not copied into the preview. An existing server name is a conflict. The command does not merge the file.

A recommendation does not approve an installation. There is no `mcp apply` command.

Registry descriptions are untrusted. A listed server is not endorsed. Tool counts and provider token overhead are `unknown` unless a later phase measures them. `chars/4` is not that measurement.

The contract is [../specifications/phase-7-mcp.md](../specifications/phase-7-mcp.md).
