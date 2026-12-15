# Unified Discovery

Use discovery when a task may need an external resource or a different development workflow.

```sh
bin/owlog discover --task "Fix camera jitter"
bin/owlog discover --task "Optimize Babylon.js mobile performance" --online
bin/owlog discover --path /path/to/project --task "Integrate the Sentry API and query live alerts" \
  --agent claude --category repos --category mcp --profile standard --online --json
```

The default command plans locally. It uses the detected stack, one focused project memory lookup where registered, bounded project skill and dependency inventories, and existing host capabilities. With `--agent`, it can also check that host’s project-local MCP configuration names. A matching configured name is reported as unverified. Project memory contributes only whether a relevant note was found. To read the note, use a separate focused recall.

`--category` may be repeated. It limits eligible engines while retaining task relevance and existing-capability checks. `--agent` accepts `codex`, `claude`, or `grok`. Omitting it keeps general local checks available. It leaves host-specific project MCP configuration out of the decision. Other agent hosts can run the generic CLI.

| Profile | Requests | Response body bytes | Research deadline | Output characters |
| --- | ---: | ---: | ---: | ---: |
| quick (default) | 8 | 512 KiB | 12 s | 1,750 |
| standard | 12 | 1 MiB | 20 s | 2,500 |
| deep | 20 | 2 MiB | 35 s | 3,200 |

The deadline starts before local planning. A monotonic check precedes each outbound request and a POSIX timer guards an active request. A slow or oversized response can end the run and leave earlier recommendations visible. Body totals exclude HTTP headers and transport framing. All profiles return at most three recommendations in total.

Only explicit online mode can send public requests. Source, manifest values, local paths, memory text, credentials and private repository names from the project stay local. Network queries use controlled vocabulary and selected public identifiers. Redirects are refused. Output shows derived signals and evidence limitations. Discovery is a review step. Installation, configuration and execution use their existing separate approval boundaries.

[Phase 10.4 benchmark and scope](../benchmarks/2026-12-09-phase-10.4-unified-discovery.md)
