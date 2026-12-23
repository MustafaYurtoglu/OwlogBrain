import { useCallback, useEffect, useMemo, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Button, ToggleButton, ToggleButtonGroup } from "react-aria-components";
import type { DesktopSnapshot, DetectedAgent, ThemePreference, WorkerError } from "./types";

type LoadState = "loading" | "ready" | "error";

const THEME_STORAGE_KEY = "owlogbrain.theme";

function resolveTheme(pref: ThemePreference): "light" | "dark" {
  if (pref !== "system") return pref;
  if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

function normalizeError(err: unknown): WorkerError {
  if (typeof err === "object" && err !== null && "message" in err) {
    const candidate = err as Partial<WorkerError>;
    return {
      code: typeof candidate.code === "string" ? candidate.code : "ENGINE_ERROR",
      message: typeof candidate.message === "string" ? candidate.message : "Failed to contact local engine.",
      actionable_hint:
        typeof candidate.actionable_hint === "string"
          ? candidate.actionable_hint
          : "Try restarting the local engine.",
      diagnostics: Array.isArray(candidate.diagnostics) ? candidate.diagnostics : [],
    };
  }
  return {
    code: "TAURI_INVOKE_ERROR",
    message: typeof err === "string" ? err : "Unable to reach the OwlogBrain desktop backend.",
    actionable_hint: "Launch OwlogBrain via the native desktop app rather than an external browser.",
    diagnostics: [],
  };
}

function agentBadge(agent: DetectedAgent): { label: string; tone: "ok" | "warn" | "muted" } {
  if (agent.detected && agent.support === "supported") {
    return { label: "Ready", tone: "ok" };
  }
  if (agent.detected) {
    return { label: "Detected · Manual Handoff", tone: "warn" };
  }
  return { label: "Not Found", tone: "muted" };
}

export function App() {
  const [themePref, setThemePref] = useState<ThemePreference>(() => {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    return saved === "light" || saved === "dark" || saved === "system" ? saved : "system";
  });
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [snapshot, setSnapshot] = useState<DesktopSnapshot | null>(null);
  const [error, setError] = useState<WorkerError | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const apply = () => {
      document.documentElement.dataset.theme = resolveTheme(themePref);
    };
    apply();
    window.localStorage.setItem(THEME_STORAGE_KEY, themePref);
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => {
      if (themePref === "system") apply();
    };
    media.addEventListener("change", listener);
    return () => media.removeEventListener("change", listener);
  }, [themePref]);

  const fetchSnapshot = useCallback(async (command: "get_desktop_snapshot" | "restart_engine") => {
    setBusy(true);
    setLoadState((prev) => (prev === "ready" ? "ready" : "loading"));
    setError(null);
    try {
      const data = await invoke<DesktopSnapshot>(command);
      setSnapshot(data);
      setLoadState("ready");
    } catch (err) {
      setError(normalizeError(err));
      setLoadState("error");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void fetchSnapshot("get_desktop_snapshot");
  }, [fetchSnapshot]);

  const detectedAgents = useMemo(
    () => (snapshot ? snapshot.agents.filter((a) => a.detected) : []),
    [snapshot]
  );
  const absentAgents = useMemo(
    () => (snapshot ? snapshot.agents.filter((a) => !a.detected) : []),
    [snapshot]
  );

  const statusTone =
    loadState === "ready"
      ? { bg: "var(--ok-bg)", fg: "var(--ok-fg)", border: "var(--ok-border)", label: "Connected" }
      : loadState === "error"
      ? { bg: "var(--err-bg)", fg: "var(--err-fg)", border: "var(--err-border)", label: "Unavailable" }
      : { bg: "var(--warn-bg)", fg: "var(--warn-fg)", border: "var(--warn-border)", label: "Connecting" };

  return (
    <div className="min-h-full flex flex-col" style={{ backgroundColor: "var(--bg)", color: "var(--text)" }}>
      <header
        className="flex flex-wrap items-center justify-between gap-4 px-6 py-4 border-b"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
      >
        <div className="flex items-center gap-3">
          <div
            aria-hidden="true"
            className="w-8 h-8 rounded-lg flex items-center justify-center font-semibold text-sm"
            style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
          >
            OB
          </div>
          <div>
            <h1 className="text-base font-semibold leading-tight tracking-tight">OwlogBrain</h1>
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              Local-first memory engine · Phase 11.3 Foundation
            </p>
          </div>
          <span
            role="status"
            aria-live="polite"
            className="ml-2 inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium border"
            style={{
              backgroundColor: statusTone.bg,
              color: statusTone.fg,
              borderColor: statusTone.border,
            }}
          >
            <span
              className="w-1.5 h-1.5 rounded-full"
              style={{ backgroundColor: statusTone.fg }}
            />
            {statusTone.label}
          </span>
        </div>

        <div className="flex items-center gap-3">
          <ToggleButtonGroup
            aria-label="Theme preference"
            selectionMode="single"
            disallowEmptySelection
            selectedKeys={[themePref]}
            onSelectionChange={(keys) => {
              const selected = Array.from(keys)[0];
              if (selected === "system" || selected === "light" || selected === "dark") {
                setThemePref(selected);
              }
            }}
            className="inline-flex rounded-lg p-0.5 border"
            style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
          >
            {(["system", "light", "dark"] as const).map((mode) => (
              <ToggleButton
                key={mode}
                id={mode}
                className="focus-ring px-2.5 py-1 text-xs font-medium rounded-md capitalize cursor-pointer transition-colors"
                style={({ isSelected }) => ({
                  backgroundColor: isSelected ? "var(--surface)" : "transparent",
                  color: isSelected ? "var(--text)" : "var(--text-muted)",
                })}
              >
                {mode}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>

          <Button
            isDisabled={busy}
            onPress={() => void fetchSnapshot("get_desktop_snapshot")}
            className="focus-ring px-3 py-1.5 text-xs font-medium rounded-lg border cursor-pointer disabled:opacity-50"
            style={{
              backgroundColor: "var(--surface)",
              borderColor: "var(--border)",
              color: "var(--text)",
            }}
          >
            Refresh
          </Button>

          <Button
            isDisabled={busy}
            onPress={() => void fetchSnapshot("restart_engine")}
            className="focus-ring px-3 py-1.5 text-xs font-medium rounded-lg cursor-pointer disabled:opacity-50"
            style={{
              backgroundColor: "var(--accent)",
              color: "var(--accent-fg)",
            }}
          >
            Restart Engine
          </Button>
        </div>
      </header>

      <main className="flex-1 w-full max-w-5xl mx-auto px-6 py-6 space-y-6">
        {loadState === "loading" && !snapshot && (
          <section
            aria-busy="true"
            className="rounded-xl border p-6 text-sm"
            style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-muted)" }}
          >
            Starting isolated bundled Python worker and negotiating JSON-RPC 2.0 protocol…
          </section>
        )}

        {loadState === "error" && error && (
          <section
            role="alert"
            className="rounded-xl border p-5 space-y-3"
            style={{
              backgroundColor: "var(--err-bg)",
              borderColor: "var(--err-border)",
              color: "var(--err-fg)",
            }}
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="text-sm font-semibold">Engine Startup Error ({error.code})</h2>
                <p className="text-sm mt-1">{error.message}</p>
                <p className="text-xs mt-2 opacity-90">{error.actionable_hint}</p>
              </div>
              <Button
                isDisabled={busy}
                onPress={() => void fetchSnapshot("restart_engine")}
                className="focus-ring shrink-0 px-3 py-1.5 text-xs font-medium rounded-lg border cursor-pointer"
                style={{ backgroundColor: "var(--surface)", color: "var(--text)", borderColor: "var(--border)" }}
              >
                Retry
              </Button>
            </div>
            {error.diagnostics.length > 0 && (
              <details className="text-xs pt-2 border-t" style={{ borderColor: "var(--err-border)" }}>
                <summary className="cursor-pointer font-medium">Sanitized diagnostics</summary>
                <pre className="mt-2 whitespace-pre-wrap font-mono text-[11px] opacity-90">
                  {error.diagnostics.join("\n")}
                </pre>
              </details>
            )}
          </section>
        )}

        {snapshot && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <section
              aria-labelledby="engine-heading"
              className="rounded-xl border p-5 space-y-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="flex items-center justify-between">
                <h2 id="engine-heading" className="text-sm font-semibold">
                  Engine &amp; Platform
                </h2>
                <span className="text-xs font-mono" style={{ color: "var(--text-muted)" }}>
                  v{snapshot.engine_version}
                </span>
              </div>

              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-xs">
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Engine Status</dt>
                  <dd className="mt-0.5 font-medium capitalize">{snapshot.status} ({snapshot.mode})</dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>RPC Protocol</dt>
                  <dd className="mt-0.5 font-mono">JSON-RPC 2.0 · v{snapshot.protocol_version}</dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Bundled Python</dt>
                  <dd className="mt-0.5 font-mono">{snapshot.python_version}</dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>SQLite Engine</dt>
                  <dd className="mt-0.5 font-mono">
                    {snapshot.sqlite_version} · {snapshot.fts5 && snapshot.fts5vocab ? "FTS5 + vocab" : "Missing FTS5"}
                  </dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Platform</dt>
                  <dd className="mt-0.5 font-mono">{snapshot.os_platform} / {snapshot.arch}</dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Runtime Source</dt>
                  <dd className="mt-0.5 font-mono">{snapshot.runtime_source}</dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Network Ports</dt>
                  <dd className="mt-0.5 font-medium">
                    {snapshot.listening_network_ports ? "Active" : "None (anonymous pipes)"}
                  </dd>
                </div>
                <div>
                  <dt style={{ color: "var(--text-muted)" }}>Privacy &amp; Writes</dt>
                  <dd className="mt-0.5 font-medium">
                    {snapshot.offline_only ? "Offline" : "Online"} · {snapshot.telemetry ? "Telemetry" : "No telemetry"} ·{" "}
                    {snapshot.writes_enabled ? "Write-capable" : "Read-only"}
                  </dd>
                </div>
              </dl>
            </section>

            <section
              aria-labelledby="agents-heading"
              className="rounded-xl border p-5 space-y-4"
              style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
            >
              <div className="flex items-center justify-between">
                <h2 id="agents-heading" className="text-sm font-semibold">
                  Detected Local AI Agents
                </h2>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                  {detectedAgents.length} found · non-executing
                </span>
              </div>

              {detectedAgents.length === 0 ? (
                <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                  No local coding agents were detected on PATH or standard application directories.
                </p>
              ) : (
                <ul className="divide-y" style={{ borderColor: "var(--border)" }}>
                  {detectedAgents.map((agent) => {
                    const badge = agentBadge(agent);
                    const toneStyle =
                      badge.tone === "ok"
                        ? { backgroundColor: "var(--ok-bg)", color: "var(--ok-fg)", borderColor: "var(--ok-border)" }
                        : { backgroundColor: "var(--warn-bg)", color: "var(--warn-fg)", borderColor: "var(--warn-border)" };
                    return (
                      <li
                        key={agent.id}
                        className="py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-3"
                        style={{ borderColor: "var(--border)" }}
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-medium">{agent.id}</div>
                          <div className="text-[11px] font-mono truncate" style={{ color: "var(--text-muted)" }}>
                            {agent.binary ?? agent.app ?? "present"}
                            {agent.reads !== "none" ? ` · reads ${agent.reads}` : ""}
                          </div>
                        </div>
                        <span
                          className="shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium border"
                          style={toneStyle}
                        >
                          {badge.label}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}

              {absentAgents.length > 0 && (
                <details className="text-xs pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                  <summary
                    className="focus-ring cursor-pointer font-medium rounded"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Not detected ({absentAgents.length})
                  </summary>
                  <p className="mt-2 text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                    {absentAgents.map((a) => a.id).join(", ")}
                  </p>
                </details>
              )}
            </section>
          </div>
        )}
      </main>

      <footer
        className="px-6 py-3 border-t text-[11px] flex flex-wrap items-center justify-between gap-2"
        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text-muted)" }}
      >
        <span>OwlogBrain Desktop · Read-only Phase 11.3 foundation</span>
        <span>Zero listening ports · Zero telemetry · Local-first bundled Python engine</span>
      </footer>
    </div>
  );
}
