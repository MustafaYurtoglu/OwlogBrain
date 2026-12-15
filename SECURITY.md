# Security Policy

## Scope & Threat Model

Owlog Brain is a local-first memory and context-recovery CLI running under the current operating-system user account.

Core security boundaries:
- **No instruction execution from memory:** Stored notes, checkpoints, and skill/MCP metadata are labeled as untrusted data and never executed.
- **Path & link isolation:** Rejects path traversal, symlinks, Windows NTFS junctions, reparse points, reserved Windows device names, and Alternate Data Streams across memory homes, project pointers, indexes, audit logs, and file pointers.
- **Credential filtering:** Refuses common secret/credential patterns before writing notes, checkpoints, or audit entries (static regex filtering is defense-in-depth and does not catch every possible secret).
- **Offline by default:** Discovery commands (`skills suggest`, `mcp suggest`, `repos suggest`, `discover`) never open a network socket unless `--online` is explicitly passed.
- **Explicit approval gates:** Skill installation and project-local hook writes require separate preview and explicit approval (`--decision explicit`). Global agent configuration files are never modified.

## Known Platform Security Limitations

- **Same-user trust boundary:** Another process running as the same OS user can read or modify `~/.owlog`, audit logs, and local approval files.
- **Windows NTFS ACLs (open release blocker for shared multi-user Windows hosts):** `os.chmod` does not enforce owner-only NTFS DACLs. Keep `OWLOG_HOME` inside a user-private profile directory (`%USERPROFILE%`) on Windows until native DACL enforcement is implemented and verified.
- **Windows reparse-point TOCTOU window:** Python `os.open` lacks `O_NOFOLLOW` / `FILE_FLAG_OPEN_REPARSE_POINT` on Windows, leaving a narrow check-then-use window between reparse verification and file open.
- **Blocking DNS timeouts:** On platforms without `SIGALRM` (including Windows), blocking OS `socket.getaddrinfo()` calls during `--online` commands do not honor socket timeouts.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately via GitHub Security Advisories for `MustafaYurtoglu/OwlogBrain` (Repository -> **Security** -> **Report a vulnerability**). Include a minimal reproduction, affected OS and Python version, and expected vs. observed behavior.
