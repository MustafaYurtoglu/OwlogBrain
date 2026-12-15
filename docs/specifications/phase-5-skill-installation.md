# Phase 5 — Secure skill installation

Status: Included in the Phase 5 local commit. No third-party skill was installed.
Date: 2026-12-06.

Phase 4 is local commit `1cc5b6cbd20f9399bf4abb52b78f8cb77febe869`. This phase adds a separate installation lifecycle. A discovery report is not approval. A preview is not approval. No command runs discovery, approval, and installation together.

No remote content is executed. Owlog does not clone a repository, extract an archive, run `npx` or `npm`, install an MCP server, or edit `~/.codex/config.toml`, `~/.claude.json`, or `~/.grok/config.toml`.

`AGENTS.md` and `CLAUDE.md` are not expanded. This Grok session did not receive those files automatically. Fresh-session automatic activation was not verified. Global agent configuration was not changed to chase that.

## Lifecycle

```text
owlog skills suggest
owlog skills quarantine
owlog skills preview
owlog skills approve
owlog skills install
owlog skills verify
owlog skills list
owlog skills rollback
owlog skills remove
```

The exact sequence is in [../guides/skill-installation.md](../guides/skill-installation.md). `--json` is available on each command. There is no `--yes` flag.

## Selection

The user names `owner/name`, a 40-character commit SHA, and one relative `SKILL.md` path. Owlog does not install the highest-scoring discovery row. Each candidate is quarantined and approved on its own. Two candidates with the same digest are the same bytes. A branch name is rejected.

## Quarantine

Files are written under `~/.owlog/quarantine/<project-id>/<manifest-digest>/`. That directory is outside the project. New directories are mode `0700`. New files are mode `0600`. The home must not sit inside the project.

Retrieval uses the Phase 4 pinned HTTPS client. The raw URL contains the commit SHA, not a branch name. The Git commit object must report the same SHA that was requested. The tree SHA is stored separately and is never labeled as the commit SHA. Each file has its own SHA-256. The manifest digest is the SHA-256 of sorted lines `path`, file SHA-256, and an executable flag (`1` or `0`). Changing that flag changes the digest. `description_sha256` is the SHA-256 of the frontmatter description and is checked again before install. Git blob modes other than `100644` and `100755` are refused. Symlinks and submodules are refused.

Limits, all hard stops:

| Limit | Value |
| --- | --- |
| Files, including a root license or notice copied into the skill | 20 |
| One file | 64 KiB |
| Total download | 256 KiB |
| Path depth | 4 |
| HTTP requests | 12 |
| Wall clock | 30 seconds |
| One response | 256 KiB, from the Phase 4 client |
| DNS and connect timeout | 2 seconds and 5 seconds |

A private or non-global address, including a public hostname that resolves to one, is refused before the connection. Redirects are revalidated and stop after two hops. The connection uses the address that was just checked.

Rejected before a quarantine directory is kept: path traversal, absolute paths, unsafe filenames, case-insensitive collisions, directory depth, symlinks, Git submodules, other special files, a truncated tree, a hard link created locally, and a Git mode other than `100644` or `100755`.

The automatic path uses an allowlist, not a short denylist of extensions. A file may be `SKILL.md`, another `.md` file, or one of `LICENSE`, `LICENSE.md`, `LICENSE.txt`, `COPYING`, `COPYING.md`, `NOTICE`, `NOTICE.md`, `AUTHORS`, and `AUTHORS.md`. Anything else stays in the quarantine and blocks approval. That includes `.html`, `.svg`, `.py`, `.sh`, `.js`, `.rb`, `.ps1`, `.command`, `.exe`, `.so`, `.dylib`, `.wasm`, and extensionless files. Executable Git mode `100755`, a leading `#!`, a NUL byte, and active content (`<script`, `javascript:`, `<?php`) also block the automatic path. Disallowed files are not stripped so the rest can be installed. A non-UTF-8 download is refused and is not stored as text.

A `SKILL.md` at the repository root is accepted only when every other blob in that revision is a root Markdown file or a license, notice, or authors file. Other directories mean the skill is not a bounded directory. Owlog refuses it instead of installing a slice.

## Inspection and license

Inspection reads the quarantined bytes, not the Phase 4 search snippet. It reuses the Phase 4 text patterns for prompt injection, credential paths, network clients, install commands, and global config edits. The allowlist and the external-reference check set `install_allowed` to false when they fail. The scan is a static inspection. It is not a guarantee that the skill is safe.

A skill is not self-contained when `SKILL.md` frontmatter contains `allowed-tools`, `dependencies`, or `requires`, including a key whose value is empty, or when any quarantined document links outside the skill directory. Markdown links and `href` or `src` values that are absolute, contain `..`, or name a path that is not in the manifest are external references. `http`, `https`, and `mailto` links are prose, not a skill-directory file. A sentence that names a dependency without one of those signals can be missed. `self_contained: false` blocks the automatic path. The finding is `external-reference`.

License evidence comes from the pinned revision: a `LICENSE`, `COPYING`, `NOTICE`, or `AUTHORS` file at the skill directory or the repository root, plus headings in that text and in the skill body. Repository-level text and skill-body text are both inputs. Every recognized heading is collected. Two different names are `conflicting`. `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `0BSD`, `Unlicense`, and `Zlib` are `known-permissive`. GPL, AGPL, LGPL, SSPL, BUSL, and EUPL are `potentially-restrictive`. Anything else is `unknown` or `missing`. Only `known-permissive` can be approved. This is not a legal determination. License and notice files are copied into the quarantine, keep their executable flag, and are part of the digest.

`install_allowed` requires `security` `no-known-blocker`, no file problem, `self_contained`, and `license_status` `known-permissive`. The value stored in `manifest.json` is replaced by this recomputation before preview, approval, and install.

## Preview, approval, and install

`preview` takes the project id, the optional agent, the repository, both Git SHAs, the manifest digest, the description hash, the license status, the security findings, the file list, files that already exist at each destination, duplicate notes, separate skill and inventory sizes, the permissions, and the rollback plan. It compares `SKILL.md` bytes. The same directory name with different bytes is not called the same skill. Preview writes nothing in the project. Warnings are a separate field from any score. Preview has no score.

`approve` and `install` require `--agent` to be `codex`, `claude`, or `grok`. There is no default. Omitting it is a usage error and does not install for Codex. `preview` may omit the agent. `approve` also requires `--decision explicit`. The words `yes`, a preview, a recommendation, and a generic instruction to continue development are not decisions. An agent must not pass `--decision explicit` unless the user issued that exact command. The library call uses the same rule.

`approve` writes `~/.owlog/installs/<project-id>/approvals/<digest>-<agent>.json` and an audit line `skills-approve`. The record binds `decision`, project id, agent, repository, commit SHA, tree SHA, skill path, skill name, manifest digest, `description_sha256`, license name, license status, security status, findings, `self_contained`, and destination. Install compares those fields with the manifest after the bytes and the policy have been recomputed. Another project, another agent, another digest, or a rewritten tree SHA does not match. A changed file changes the digest and invalidates the approval. A changed description fails the description hash even if someone edits the manifest by hand. Flipping `install_allowed` in `manifest.json` does not authorize install. Another process running as the same operating-system user can forge the approval file and the audit log. The record is not a signature. The audit actor field is not proof of who typed the command.

`install` takes the project writer lock, reloads the quarantine, rehashes every file, and requires both the approval file and the audit line. It refuses an unmanaged directory and a managed directory whose bytes no longer match. It copies into a sibling staging directory with `O_EXCL` and `O_NOFOLLOW`, then renames it into place. A leftover `.owlog-staging-*` directory from an interrupted attempt is removed first. Paths are checked to stay inside the project and to not be the three global config files.

Destinations that were verified for this implementation:

| Agent | Project path | Basis |
| --- | --- | --- |
| Codex | `.agents/skills/<name>/` | OpenAI customization docs and the local research note. Older `.codex/skills` is compatibility only and is not the install path. A fresh fetch of the ChatGPT Learn skills page during Phase 5 did not replace that note. |
| Claude Code | `.claude/skills/<name>/` | Claude docs and the local research note. `/Applications/Claude.app` was not present. |
| Grok | `.grok/skills/<name>/` | The installed user guide at `~/.grok/docs/user-guide/08-skills.md`: project scope is `<repo>/.grok/skills/<name>/`. |

Global skill directories are not used. Owlog does not symlink one agent at another. The same guide says Grok also loads `.agents/skills` and `.claude/skills`, so a second copy can be read twice. Separate copies cost the sum of the file bytes on disk and can add the skill text again if the agent loads both. Provider-side context deduplication was not measured.

## Inventory, verify, rollback

The inventory is `~/.owlog/installs/<project-id>/inventory.json`. It stores the skill name, repository, commit SHA, tree SHA, skill path, manifest digest, description hash, destination, agent, timestamp, approval digest, per-file hashes, and the previous managed digest. It does not store skill bodies. Unmanaged directories are not listed and are not removed. Owlog does not take ownership of a directory it did not install.

`verify` hashes the installed files and reports a mismatch. `rollback` and `remove` stop if the installed bytes differ from the inventory, and they leave those files in place. When a previous managed digest exists, rollback restores that archived copy. When it does not, rollback deletes only the managed directory. `remove` deletes the managed directory and does not restore the previous one.

## Context

Skill bytes and inventory bytes are counted separately. `context_token_estimate` is `skill bytes // 4` for `SKILL.md` only. It is not provider usage and it is not a subscription saving. Installed skills are not copied into `AGENTS.md` or `CLAUDE.md`. `context_always` stays 0. Whether an agent loads a skill on demand is that agent's behavior. Owlog does not claim a measured token reduction.

## Tests

`python3 -m unittest discover -s tests` covers the Phase 5 fixture cases in `tests/test_install.py`: a pinned commit, a branch name, a commit SHA that does not match, a digest change after approval, missing approval, another project, another agent, an omitted agent, `--decision yes`, prompt injection, an unsafe frontmatter name, scripts, an HTML file, a shebang, an unexpected Git mode, an executable license file, a link outside the skill directory, symlinks, traversal, case collision, depth, a Git submodule, an oversized file, a missing license, a conflicting license, a restrictive license, the same `SKILL.md` bytes, an unmanaged directory, an interrupted staging directory, a lock held by another thread, a modified install, a rewritten approval tree SHA, rollback to a previous managed revision, removal that leaves a handmade skill, project isolation, global config sentinels, a hostname that resolves to `127.0.0.1`, an offline transport, an unbounded root skill, and audit lines that do not contain the skill body. The filesystem lifecycle uses a temporary project and a fixture skill. It does not install a third-party skill. HTTP is mocked except the private-address test, which fails before a connection. Existing security assertions were not weakened. The standard-library allowlist is unchanged.

an external multi-package pilot project and other external local projects are still refused by stack detection. Tests use temporary projects.
