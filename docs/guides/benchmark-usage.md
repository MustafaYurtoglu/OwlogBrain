# Benchmark usage

`owlog benchmark run` prints one JSON report and leaves no fixture behind. It does not start an agent, install a skill, start an MCP server, or call a provider.

```text
/path/to/OwlogBrain/bin/owlog benchmark run
/path/to/OwlogBrain/bin/owlog benchmark run --scale 10 --lifecycle-samples 2
```

Repeat `--scale` to choose history sizes. Each value must be from 1 to 1,000. `--lifecycle-samples` must be from 1 to 20. The default sizes are 10, 50, 100, 500, and 1,000, with 7 lifecycle samples.

The report has three labels:

- `A` is a local measurement.
- `B` is a simulated workflow, including the handoff story and the hook process.
- `C` is an actual provider measurement. T1–T8 are `C` and `not-run`.

`token_estimate` uses `chars/4`. `provider_tokens` stays `unobservable`. A row can be smaller and still fail when `missing_facts` is not empty.

The command refuses a working directory whose path contains `an external multi-package pilot project` or `other external local projects`. It uses a temporary home, so it does not add records to `~/.owlog`. The parent process blocks new sockets. A fixture transport for skills or MCP is in-process data, not a registry call.

Lifecycle rows include subprocess time and in-process time. The subprocess time includes starting Python. Neither number is provider latency.
