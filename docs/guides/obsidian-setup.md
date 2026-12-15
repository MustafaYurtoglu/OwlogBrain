# Obsidian setup

Status: Optional viewer. Not required for the CLI.
Date: 2026-12-05. Obsidian 1.15.1 is installed on this Mac. No vault was created by Owlog, and no community plugin was installed.

Owlog Brain stores canonical notes as Markdown. Obsidian can display one project's notes. It is not a second store, and it is not part of the trust path. `owlog remember` is still the only way to add a confirmed record.

## Vault path

Open this folder and nothing above it:

```text
~/.owlog/projects/path-47af74c4f2c91ac8/memory
```

That directory is the Markdown for the Owlog Brain repository, project id `path-47af74c4f2c91ac8`. It is the right vault because:

- The files there are the canonical records. Obsidian does not need a copy.
- The folder does not contain `index.sqlite`, `audit.jsonl`, `bench.jsonl`, `project.json`, or the global store.
- Another project's notes are in a different `projects/<id>/memory` directory and are not in this vault.
- The CLI reads these same files when Obsidian is closed.

Do not open `~/.owlog` as a vault. That folder also contains every project, both SQLite files, and the audit log.

## Manual steps

1. Open Obsidian 1.15.1.
2. Choose **Open folder as vault**. If a vault list is already showing, use **Open** next to **Open folder as vault**.
3. Select `~/.owlog/projects/path-47af74c4f2c91ac8/memory`.
4. If Obsidian offers Sync, close that dialog. Do not sign in. Do not turn Sync on.
5. Open **Settings → Community plugins**. Leave **Restricted mode** on. Do not browse or install plugins.
6. Open **Settings → Editor**. Set **Default view for new tabs** to **Reading view**.
7. Do not move this folder into iCloud Drive or Dropbox. Syncing `~/.owlog` is unsupported.

Obsidian will create a `.obsidian/` directory inside the memory folder. Owlog ignores that directory. It is Obsidian's settings, not a memory record.

## Supported

- Reading the existing notes.
- Closing Obsidian. `bin/owlog recall` and `bin/owlog status` keep working.
- Leaving the vault closed forever. The CLI does not start Obsidian.

## Unsupported

These actions do not become confirmed memory. Phase 1.1 does not change the trust rules to accept them.

| Action in Obsidian | What Owlog does |
| --- | --- |
| Edit the body so the normalized text changes | `owlog status` reports `ignored: ... hash`. `owlog recall` omits the note. The previous text is not kept in Markdown or restored from SQLite |
| Add only a trailing newline | The hash ignores outer whitespace, so the note can still match |
| Reorder the existing frontmatter keys without changing values | The parser can still accept the file. Other frontmatter rewrites often will not |
| Rename a note | `status` reports `schema`. Recall does not return it |
| Create a note | No audit line is written. `status` reports `schema`. Recall does not return it |
| Delete a note | Recall stops returning it. `status --rebuild` does not recreate it |

SQLite is a search cache. It is not a backup and it is not a source of truth.

## Recovery

- If an edit is still undoable in Obsidian, undo it until the file matches the last `owlog remember` output, then leave Reading view.
- If a note was renamed, rename it back to `<id>.md`, using the `id` inside the file. Do not invent a new name.
- If a note was deleted or the body was saved over, restore the file from your own backup. Owlog has no second copy of the body.
- A `*.owlog-tmp` file left beside a note is an unfinished write. `owlog status` lists it and does not promote it. The previous note, when the replace failed, is still the real file.
- If recall says the index is corrupt or missing, run:

```text
/path/to/OwlogBrain/bin/owlog status --path /path/to/OwlogBrain --rebuild
```

Rebuild reads the Markdown that still passes the hash and audit checks. It does not repair a hand-edited body.

## Trust

Obsidian runs as the same user as the CLI. File modes do not stop it from writing. Reading view is a convention, not a lock. A note becomes searchable only after `owlog remember` appends an audit line and stores a matching `content_hash`.
