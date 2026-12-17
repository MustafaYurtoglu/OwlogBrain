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
- **Privileged Windows access:** Administrators can take ownership or use backup and restore privileges, and SYSTEM retains access. The memory DACL targets other ordinary local users.
- **Windows reparse-point TOCTOU window:** ACL inspections open the object with `FILE_FLAG_OPEN_REPARSE_POINT` and check its handle attributes and resolved path. Other storage operations still reopen pathname components. Keep the home's ancestors under trusted control. Handle-relative storage operations are deferred to Phase 10.5.7B.
- **Blocking DNS timeouts:** On platforms without `SIGALRM` (including Windows), blocking OS `socket.getaddrinfo()` calls during `--online` commands do not honor socket timeouts.

## Windows private memory storage

New default and custom homes are created relative to a checked parent handle on fixed local NTFS with a protected DACL supplied at creation. It grants inheritable full control to the current user SID and SYSTEM. The owner and effective allow entries are checked using Win32 handles. A secure existing home can retain its existing ACL, including inherited Administrator access or an OWNER RIGHTS entry for the verified current owner. Broad grants, unsupported ACE types, unreadable security descriptors and non-NTFS or network homes are refused.

Private home directories propagate their DACLs to Markdown memory, checkpoints, SQLite files and journals, audit logs, locks, quarantine, home-side rollback and same-directory temporary files. Windows SQLite connections require a build with verifiable memory temp-store support and select it for temporary SQL data. The policy applies to files inside the private memory home. Project files, project-side integration backups and installed skills retain their project permissions.

Owlog inspects existing ACLs without modifying them. See the [Windows validation guide](docs/guides/windows-validation.md) for migration with owner approval. Native Windows checks cover descriptor creation, inheritance and refusal on temporary fixtures. Independent access-denial verification with a second ordinary Windows account remains required before declaring support for shared Windows hosts.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately via GitHub Security Advisories for `MustafaYurtoglu/OwlogBrain` (Repository -> **Security** -> **Report a vulnerability**). Include a minimal reproduction, affected OS and Python version, and expected vs. observed behavior.
