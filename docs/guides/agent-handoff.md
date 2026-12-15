# Agent handoff

Use this to resume work in a fresh session without the previous conversation.

```text
/path/to/OwlogBrain/bin/owlog checkpoint handoff --path /path/to/project --to claude
```

Run it in the receiving session, or paste the output as untrusted reference data. If `status` is `stale` or `invalid`, verify the repository before relying on the checkpoint.

The recipient can be `codex`, `codex-desktop`, `claude`, `grok`, `gemini`, or `antigravity`. The handoff prioritizes the current task, completed work, pending work, architecture decisions, blockers, observed tests, saved Git state and next action. It includes the checkpoint ID and source host, with staleness and truncation indicators where applicable. The default cap is 2,400 characters. Use `checkpoint latest` for more details and focused recall for other project facts.

## Switching agents

Save with `--agent` set to the agent that is stopping, then hand off. The next agent saves again with its own `--agent`. Old item files stay in the history until the 20-file cap drops them. They are not rewritten to look like the new agent's current status.

## Automatic saves

Save a semantic checkpoint before a planned stop, handoff or compaction. Optional hooks track mechanical repository state separately. See the [checkpoint specification](../specifications/phase-6-checkpoints.md).

A unit test in `tests/test_checkpoint.py` simulates a second reader. That test is not a verified provider session.

The legacy `--approved` option records a caller’s claim. Anyone running as the same local user can pass it or change the store. It cannot demonstrate consent, create skill installation approval, or grant permissions. Dirty state comparisons use bounded content and index fingerprints of eligible Git-reported paths. Unsupported, sensitive, oversized, or racing inputs yield unknown coverage and conservative staleness. Checkpoints store only digests, never diffs or file contents.

Optional Codex and Claude session-start hooks can return a smaller reference from the same validated current pointer. Grok and unverified Desktop sessions use the manual fallback in this guide. See the [lifecycle guide](lifecycle-hooks.md).
