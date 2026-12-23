# Skill installation

Phase 5 installs one already quarantined skill into one project. The contract is [../specifications/phase-5-skill-installation.md](../specifications/phase-5-skill-installation.md). Discovery is [skill-discovery.md](skill-discovery.md). `owlog` is not on `PATH`.

Use a temporary `--home` for experiments. The commands below use the default home only when you mean to touch `~/.owlog`.

## Command sequence

Nothing here may be collapsed into one command. A report, a preview, and the word "yes" are not approval.

```text
/path/to/OwlogBrain/bin/owlog skills suggest --path /path/to/project --online --budget standard
/path/to/OwlogBrain/bin/owlog skills quarantine --path /path/to/project --repository owner/name --commit <40-hex> --skill-path path/to/SKILL.md
/path/to/OwlogBrain/bin/owlog skills preview --path /path/to/project --digest <64-hex> --agent grok
/path/to/OwlogBrain/bin/owlog skills approve --path /path/to/project --digest <64-hex> --agent grok --decision explicit
/path/to/OwlogBrain/bin/owlog skills install --path /path/to/project --digest <64-hex> --agent grok
/path/to/OwlogBrain/bin/owlog skills verify --path /path/to/project
/path/to/OwlogBrain/bin/owlog skills list --path /path/to/project
```

Rollback restores the previous Owlog-managed revision, or removes the managed files when there is no previous revision:

```text
/path/to/OwlogBrain/bin/owlog skills rollback --path /path/to/project --destination .grok/skills/<name>
```

Remove deletes the managed skill and does not restore the previous revision. When a destination is shared by multiple owners (`.agents/skills/<name>` shared by `codex` and `antigravity`), pass `--agent <owner>` to detach one owner without deleting files still needed by the other:

```text
/path/to/OwlogBrain/bin/owlog skills remove --path /path/to/project --destination .grok/skills/<name>
/path/to/OwlogBrain/bin/owlog skills remove --path /path/to/project --destination .agents/skills/<name> --agent antigravity
```

Add `--json` for one JSON object. `--agent` is `codex`, `claude`, `grok`, `antigravity`, or `gemini`. `approve` and `install` require it. There is no default. `approve` also requires the literal `--decision explicit`. `yes`, a preview, and a recommendation are usage errors, not approvals. `preview` may omit `--agent`.

## What you are approving

The approval matches one explicit decision, one project id, one agent, one repository, one commit SHA, one tree SHA, one skill path, one skill name, one manifest digest, one description hash, the license name and status, the security status, the findings, whether the skill is self-contained, and one destination. Codex and Google Antigravity share `.agents/skills/<name>` via multi-owner tracking: approving and installing the same digest for the second host verifies bytes on disk and attaches ownership without duplicating or overwriting files, while a conflicting digest is refused until other owners detach. Gemini CLI installs to `.gemini/skills/<name>`, Claude Code to `.claude/skills/<name>`, and Grok to `.grok/skills/<name>`. Owlog does not symlink directories together. Grok also reads `.agents/skills` and `.claude/skills`, so two copies can both be loaded. That does not prove the provider deduplicates context.

Quarantine refuses a branch name, a commit SHA that the source does not confirm, a private address, and a repository-root skill that is mixed with other project files. The automatic path allows documentation and license files only. Executable permissions, a shebang, unknown file types, active content, a link or frontmatter dependency outside the skill directory, and a non-permissive or missing license can be quarantined for inspection and cannot be approved. An agent must not treat a recommendation or a request to continue development as `--decision explicit`.

The audit log records `skills-quarantine`, `skills-approve`, `skills-install`, `skills-rollback`, and `skills-remove` without the skill body. Another process running as the same user can write that log. It is not a signature.

## What install will not do

It will not overwrite a skill directory Owlog did not create. It will not overwrite a managed skill whose files changed. It will not write `~/.codex/config.toml`, `~/.claude.json`, `~/.grok/config.toml`, `~/.gemini/settings.json`, `~/.gemini/config/mcp_config.json`, `~/.gemini/config/hooks.json`, or a global skills directory. It will not run the skill. A static scan is not a safety guarantee. A license name is not a legal determination. `context_token_estimate` is `SKILL.md` bytes divided by 4. It is not a measured token saving.

an external multi-package pilot project and other external local projects are refused.
