# ADR-004 — Desktop Application Architecture

Status: Accepted by project owner (Phase 11.1 — subject to Phase 11.2–11.6 validation gates).
Date: 2026-12-23.
Depends on: [ADR-001](ADR-001-technology-stack.md), [ADR-002](ADR-002-memory-storage.md), [ADR-003](ADR-003-security-boundaries.md).
Paired with: [ADR-005](ADR-005-python-sidecar-and-ipc.md), [Phase 11.1 Report](2026-12-23-phase-11.1-desktop-architecture-and-skill-research.md).

## Context

Phase 10.5 closed the cross-platform foundation for Owlog Brain on macOS (Apple Silicon) and Windows 11 (64-bit), verifying `6/6` hosted CI jobs, `19/19` physical Windows 11 independent non-admin isolation checks, and `8/8` isolated POSIX CLI + `30/30` targeted security/repository tests on physical macOS.

Phase 11 introduces a minimalist, modern, local-first desktop application with macOS and Windows as first-class platforms. Key invariants:
- Preserve the existing zero-dependency Python 3.12+ / SQLite FTS5 / canonical Markdown engine (`owlog/`) without rewriting business logic or duplicating security invariants.
- Ordinary end users must never use a terminal or manually install Python, Node.js, Rust, or developer runtimes.
- Low startup latency, low idle RAM/CPU footprint, offline-first operation, no telemetry, no background daemons, no mandatory cloud account or subscription.
- Permissive licensing compatible with Owlog Brain's Apache-2.0 license.

## Options Evaluated

1. **Tauri v2 + React + TypeScript** (OS WebView: macOS `WKWebView`, Windows `WebView2`; Rust shell; bundled Python worker via ADR-005).
2. **Electron + React + TypeScript** (bundled Chromium + Node.js; bundled Python worker).
3. **PySide6 / Qt** (Qt 6 C++ bindings running directly in-process with Python).
4. **Wails (v2/v3) + React + TypeScript** (OS WebView + Go shell; bundled Python worker).

### Decision Provenance

- **Owner-confirmed decisions:** Approved desktop stack (`Tauri v2`, `React 19`, `TypeScript`, `Vite`, `Tailwind CSS`, `React Aria Components`, existing Python/SQLite/Markdown core); macOS and Windows first-class parity; offline-first operation; no paid services, no telemetry, no background daemons, no full engine rewrite.
- **Agent-observed technical findings (unmeasured until packaged builds exist):** Framework footprint ranges below are **unmeasured engineering targets / published ecosystem ranges** — not yet measured on a packaged Owlog Desktop binary; `tauri-driver` macOS `WKWebView` limitations and OS WebView update dependencies are documented architectural trade-offs to verify empirically in Phases 11.2–11.6.

### Summary Assessment

| Criterion | Tauri v2 + React + TS | Electron + React + TS | PySide6 / Qt | Wails + React + TS |
| --- | --- | --- | --- | --- |
| **Shell footprint (excl. Python; unmeasured engineering targets)** | Target ~5–15 MB installer, ~30–60 MB RAM, <0.5 s start | Typical ~90–150+ MB installer, ~150–300+ MB RAM, 1–3 s start | Typical ~40–80 MB Qt libs, ~60–110 MB RAM, 0.5–1.5 s start | Target ~6–15 MB installer, ~35–65 MB RAM, <0.5 s start |
| **Security & capability model** | Strongest local isolation: compile-time Rust + v2 capability ACLs, strict CSP, no Node in renderer; **still depends on OS WebView security updates** (`WKWebView` / `WebView2`) | Mature if hardened (`contextIsolation`, `sandbox`), larger bundled Chromium attack surface + frequent app-level CVE patch cadence | In-process Python (no process sandbox between UI and core) | Good Go boundary, less granular capability model than Tauri v2; depends on OS WebView updates |
| **UI polish & accessibility** | First-class modern web UI + React Aria / Radix WCAG 2.2 AA primitives + native VoiceOver/Narrator via WebView | Same React UI + identical Chromium rendering, heavier resource cost | Native widgets look dated or require QML; weaker modern minimalist design-system ergonomics | Same React UI as Tauri; smaller desktop plugin/signing ecosystem |
| **Packaging & signing** | Built-in `.dmg`/`.app` + `.msi`/NSIS bundlers, notarization & Authenticode tooling | Mature (`electron-builder`/Forge), very large bundles + Chromium update burden | Complex (`Nuitka`/`PyInstaller`/briefcase), Qt plugin bundling pitfalls | Solid basic bundlers; less mature macOS notarization/sidecar ergonomics than Tauri v2 |
| **Licensing** | MIT OR Apache-2.0 (fully compatible with Apache-2.0) | MIT (fully compatible) | **LGPL-3.0** or paid Commercial license (dynamic-linking & relinking compliance obligations) | MIT (fully compatible) |
| **Long-term maintainability** | High: Rust already audited in ADR-001; active Tauri v2 ecosystem; typed Rust↔TS IPC | High JS familiarity, but high Chromium security-update maintenance overhead | Medium: Qt/QML specialization + LGPL packaging care | Medium: adds Go as a 3rd language alongside Python + TypeScript with smaller ecosystem |

## Decision

Adopt **Tauri v2 + React + TypeScript** for the Phase 11 desktop shell and UI:
- **Shell:** Tauri v2 (Rust) managing window lifecycle, OS file/folder pickers, capability lockdown, explicit approval gates, and the bundled Python sidecar supervisor (ADR-005).
- **Frontend:** React 19 + TypeScript (strict mode) + Vite + Tailwind CSS + **React Aria Components** (Apache-2.0, primary accessible primitives) or **Radix Primitives** (MIT) for WCAG 2.2 AA keyboard, focus-ring, dialog, and screen-reader fidelity.
- **Core engine:** Unchanged Python `owlog/` package invoked strictly through the local portless JSON-RPC worker defined in ADR-005.
- **Untrusted content rendering:** Notes, checkpoints, and remote discovery metadata are rendered as **strictly sanitized Markdown or plain structured text** with raw HTML disabled, external links intercepted by Rust (`shell:open` restricted to validated `https://` URLs with confirmation or explicit click), and zero inline script execution (`script-src 'self'`).

## Trade-Offs Accepted

1. **OS WebView security-update dependency:** Avoiding bundled Chromium removes app-level Chromium CVE repackaging, but Tauri v2 **still depends on timely host OS WebView security updates** (Apple macOS `WKWebView` / OS updates and Microsoft Windows `WebView2` Evergreen updates). Owlog mitigates WebView exposure with strict CSP (`default-src 'self'; script-src 'self'`), raw-HTML-disabled Markdown rendering, and zero direct WebView filesystem/shell privileges.
2. **WebKit (`WKWebView`) vs. Chromium (`WebView2`) differences:** Unlike Electron, macOS and Windows use different OS WebViews. Mitigated by keeping CSS modern-baseline conservative, testing frontend flows in Playwright on both `chromium` and `webkit`, and verifying native builds on both physical macOS and Windows 11.
3. **macOS `tauri-driver` WebDriver gap:** Apple does not expose a native WebDriver for embedded `WKWebView`, so `tauri-driver` E2E runs on Windows CI while macOS combines Rust integration tests, Playwright WebKit UI tests, and native smoke checks.
4. **Three languages in the repo (Python core, thin Rust supervisor, TypeScript UI):** Controlled by keeping the Rust layer minimal and strictly infrastructural (supervisor, typed command router, OS dialogs, approval gate) — zero memory/indexing/discovery domain logic in Rust.
5. **Windows WebView2 runtime:** Preinstalled on Windows 11 (our first-class Windows target); Tauri's bootstrapper handles edge cases cleanly without shipping a ~120 MB Chromium copy.
6. **Code signing & notarization are distribution considerations, not development prerequisites:** Apple Developer ID / notarization and Windows Authenticode certificates apply to public end-user distribution (Phase 11.6) and do not block Phases 11.2–11.5 development or CI verification.

## Consequences

- Zero LGPL compliance risk (unlike PySide6) and no app-bundled Chromium patching treadmill (while remaining aware of OS WebView security update dependency).
- **Unmeasured engineering targets (to be verified on real packaged builds in Phase 11.6, not yet measured):** desktop shell + bundled Python runtime targets ~45–75 MB compressed installer and ~70–120 MB active RAM (compared against typical Electron + Python ranges of ~180–250 MB installer and ~220–400 MB RAM). No production RAM or installer size is claimed before a packaged binary exists.
- All desktop UI writes flow through typed Tauri commands validated in Rust before reaching the Python worker.
- Desktop UI implementation begins only after Phase 11.2 Python RPC & runtime bundling gates pass owner review.

## What Would Reverse This

- Phase 11.2 spike reveals an unsolvable macOS notarization or Windows SmartScreen blocker specific to Tauri v2 that does not affect Electron.
- Cross-WebView rendering or accessibility defects on `WKWebView` vs. `WebView2` prove unacceptably expensive to maintain compared to Electron's single Chromium engine.
- Tauri v2 introduces breaking Windows 11 / macOS regressions without timely upstream fixes.
