# Grok integration observation

Date: 2026-12-09. This file records what was observed. It is not a simulated lifecycle test, and it is not approval to install an MCP server.

## Observed

- The user said project trust was granted and the project-local Grok hooks were applied manually.
- `.grok/hooks/owlog.json` is on disk and contains six handlers: `SessionStart`, `Stop`, `StopCancelled`, `PreCompact`, `PostCompact`, and `SessionEnd`. The command is the absolute launcher. The arguments are a list, so the runner does not use a shell.
- This session did not run `grok inspect`. The user reported that an earlier `grok inspect` showed `projectTrusted: true` and the six hooks.
- `grok --version` in this session printed `grok 1.0.106 (f5c6f2a85b5a)`. That binary was not shown to be the process that wrote the mechanical file.
- `mechanical.json` for project `path-47af74c4f2c91ac8` contains `agent: grok`, `event: task-complete`, `semantic_preserved: true`, and semantic checkpoint `20261209T083309Z-509d2d`. The stored commit is `4c5554e43d2e24939150326af4ba710700c76622`.
- No `session-start`, `pre-compact`, `post-compact`, or `session-end` value was present in that file. Those events are not claimed to have run.

## Not claimed

`tests/test_lifecycle.py` still uses fixture payloads. A repeated unchanged `Stop` in that test does not rewrite `mechanical.json`. A live replay was not sent, because the working tree no longer matches the stored Git facts and the handler would be allowed to refresh the file.

## Version control

The hook file contains this machine's absolute project path. `.gitignore` excludes `.grok/hooks/owlog.json`. The file stays on disk. The hooks were not disabled.
