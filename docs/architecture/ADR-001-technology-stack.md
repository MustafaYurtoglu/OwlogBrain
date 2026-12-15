# ADR-001 — Technology stack

Status: Accepted and implemented for Phase 1.
Date: 2026-12-05.

## Context

Owlog Brain Phase 1 is a local CLI with four commands, a Markdown memory store, and a rebuildable SQLite FTS5 index. The laptop is an Apple M3 with 16 GiB. Docker, paid APIs, and a desktop shell are out of scope. Node.js 25.6.1, Python 3.14.6, and Rust 1.99 are all installed. The earlier research note preferred Python. This ADR checks that choice against the other two, using the audit in [(excluded local machine audit)](../research/(excluded local machine audit)).

## Options

### TypeScript on Node.js 25

| Criterion | Assessment |
| --- | --- |
| Development speed | Fast for JSON and TOML config later. Phase 1's store does not need that yet |
| SQLite FTS5 | `node:sqlite` loads and prints an experimental warning on this Node. A native binding such as `better-sqlite3` is a compiled dependency |
| Dependency overhead | TypeScript, a test runner, and a SQLite package would be the first installs |
| CLI distribution | `node owlog.js` works on this machine. A single binary needs an extra packager |
| Apple Silicon | Node is already an arm64 Homebrew build |
| Testing | Good, after a test dependency is added |
| Portability | Good where Node 22+ exists. The experimental SQLite API can change |
| Later MCP | Official TypeScript SDK exists in the MCP organization. Not required in Phase 1 |
| Later desktop | A Node core can sit behind a desktop shell. Phase 1 does not build one |
| Security | A smaller dependency tree is safer. Starting with a toolchain install does the opposite |
| Maintenance | Two package ecosystems if `npx skills` remains a separate optional tool |

### Python 3.14

| Criterion | Assessment |
| --- | --- |
| Development speed | Highest for this slice. The standard library already contains `sqlite3`, `pathlib`, `hashlib`, `json`, `argparse`, and `unittest` |
| SQLite FTS5 | Verified on this interpreter: virtual table, `porter unicode61`, and `bm25()` |
| Dependency overhead | Zero for Phase 1 |
| CLI distribution | `python3 -m owlog` using the Homebrew Python already on the machine. A venv can wait |
| Apple Silicon | The installed interpreter is arm64 |
| Testing | `unittest` is enough. No pytest requirement |
| Portability | Any CPython 3.11+ with SQLite compiled with FTS5. Phase 1 tests must fail clearly if FTS5 is missing. `tomllib` exists from 3.11 and is unused until MCP config rendering |
| Later MCP | `modelcontextprotocol/python-sdk` HEAD `77001c96f9507be0f4d009b83210a384a5e08bda`, MIT. Add it in the phase that opens a socket, not before |
| Later desktop | A desktop app can spawn the same CLI. The store stays files and SQLite |
| Security | No install scripts. The process does not need network permission for Phase 1 |
| Maintenance | One language for the core. Node stays an optional host for the skills CLI |

### Rust 1.99

| Criterion | Assessment |
| --- | --- |
| Development speed | Lowest for a four-command memory tool. The compiler is already installed, so this is a product-cost argument, not a missing-toolchain argument |
| SQLite FTS5 | `rusqlite` with the `bundled` feature would pin SQLite and FTS5. That is the strongest embed story |
| Dependency overhead | Cargo crates and a build directory |
| CLI distribution | Best of the three: one static-ish binary |
| Apple Silicon | The installed toolchain targets this machine |
| Testing | `cargo test` is excellent |
| Portability | Excellent once built |
| Later MCP | Possible. Extra work before there is a server |
| Later desktop | The binary is easy to ship beside a UI |
| Security | A bundled SQLite avoids linking surprises. The crate graph still needs review |
| Maintenance | Worth it if Owlog must be copied onto machines without Python. That is not the current constraint |

## Decision

Phase 1 is **Python 3.11 or newer, standard library only**, developed and tested on the installed CPython 3.14.6.

Node remains the runtime for a future, explicitly invoked `npx skills` call. It is not the language of the memory database. Rust remains available if distribution onto machines without Python becomes a real requirement. It is not the MVP.

## Consequences

- The implementation must not add `requirements.txt` entries in Phase 1.
- The index is created with Python's `sqlite3`, which on this machine is SQLite 3.53.4, not the 3.51.0 CLI.
- A missing FTS5 build is a startup error with a plain message, not a silent fallback to `LIKE`.
- MCP and embeddings stay behind later ADRs so this decision does not drag in the Python MCP SDK or Ollama.

## What would reverse this

- `node:sqlite` loses the experimental warning and gains a documented FTS5 guarantee on the Node version Owlog supports.
- Phase 1 tests show that `sqlite3` on the target Pythons cannot create `fts5`.
- Owlog must ship to computers that do not have Python, and a single binary becomes the product requirement.
