# Contributing to Owlog Brain

Thank you for your interest in Owlog Brain.

## Design Principles

- **Local-first and offline by default:** No network call is made unless a command explicitly requests `--online`.
- **Standard-library Python core:** Production code under `owlog/` and `bin/` must not introduce third-party runtime dependencies.
- **Untrusted-data discipline:** Stored notes, checkpoints, repository manifests, and external registry metadata are treated as untrusted data — never executable instructions.
- **Cross-platform parity:** Changes should preserve macOS and Windows compatibility (see [docs/guides/windows-validation.md](docs/guides/windows-validation.md)).

## Development Workflow

1. Fork or clone the repository and create a feature branch from `main`.
2. Ensure Python 3.12, 3.13, or 3.14 is available with SQLite `FTS5` and `fts5vocab`.
3. Keep all test data inside temporary directories (`--home` / `tempfile.TemporaryDirectory`) — never read or modify `~/.owlog` during tests.
4. Run the test suite before opening a pull request:
   ```sh
   python3 -B -m unittest discover -s tests
   ```
5. Do not commit local agent enrollment files containing machine-specific absolute paths (`AGENTS.md`, `CLAUDE.md`, `.grok/hooks/owlog.json`), local `.owlog/` pointers, credentials, or raw agent transcripts.

## Ongoing Multi-Machine Workflow (macOS & Windows)

- Keep **one** public-safe repository (`MustafaYurtoglu/OwlogBrain`) as the single source of truth for all ongoing code, test, and documentation changes.
- Develop on feature branches, run the local test suite and offline hygiene checks, and verify both `macos-latest` and `windows-latest` GitHub Actions jobs before merging to `main`.
- Keep private project memory (`~/.owlog`) and any historical private archives strictly outside the repository — never copy or sync `~/.owlog` into Git or cloud-sync folders (iCloud, Dropbox, OneDrive).

## Licensing

By submitting a contribution, you agree that your contribution will be licensed under the [Apache License 2.0](LICENSE).
