import { ChevronDown, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { Button, ToggleButton, ToggleButtonGroup } from "react-aria-components";
import { StatusBadge } from "../components/StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type { DesktopSnapshot, Locale, ThemePreference } from "../types";

interface SettingsViewProps {
  themePref: ThemePreference;
  onChangeTheme: (theme: ThemePreference) => void;
  locale: Locale;
  onChangeLocale: (locale: Locale) => void;
  snapshot: DesktopSnapshot | null;
  snapshotLoading?: boolean;
  busy: boolean;
  onRestartEngine: () => void;
}

export function SettingsView({
  themePref,
  onChangeTheme,
  locale,
  onChangeLocale,
  snapshot,
  snapshotLoading = false,
  busy,
  onRestartEngine,
}: SettingsViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{t("settings.title")}</h1>
        <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
          {t("settings.subtitle")}
        </p>
      </div>

      {/* Appearance & Language */}
      <section className="card rounded-xl overflow-hidden">
        <div className="p-5 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold">{t("settings.appearance")}</h2>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              {t("settings.appearanceDesc")}
            </p>
          </div>
          <ToggleButtonGroup
            aria-label={t("settings.appearance")}
            selectionMode="single"
            disallowEmptySelection
            selectedKeys={[themePref]}
            onSelectionChange={(keys) => {
              const selected = Array.from(keys)[0];
              if (selected === "system" || selected === "light" || selected === "dark") {
                onChangeTheme(selected);
              }
            }}
            className="inline-flex rounded-lg p-0.5 border"
            style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
          >
            {(
              [
                ["system", t("settings.themeSystem")],
                ["light", t("settings.themeLight")],
                ["dark", t("settings.themeDark")],
              ] as const
            ).map(([id, label]) => (
              <ToggleButton
                key={id}
                id={id}
                className="focus-ring px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer"
                style={({ isSelected }) => ({
                  backgroundColor: isSelected ? "var(--surface)" : "transparent",
                  color: isSelected ? "var(--text)" : "var(--text-muted)",
                })}
              >
                {label}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
        </div>

        <div
          className="p-5 border-t flex flex-wrap items-center justify-between gap-4"
          style={{ borderColor: "var(--border)" }}
        >
          <div>
            <h2 className="text-sm font-semibold">{t("settings.language")}</h2>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              {t("settings.languageDesc")}
            </p>
          </div>
          <ToggleButtonGroup
            aria-label={t("settings.language")}
            selectionMode="single"
            disallowEmptySelection
            selectedKeys={[locale]}
            onSelectionChange={(keys) => {
              const selected = Array.from(keys)[0];
              if (selected === "en" || selected === "tr") {
                onChangeLocale(selected);
              }
            }}
            className="inline-flex rounded-lg p-0.5 border"
            style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
          >
            <ToggleButton
              id="en"
              className="focus-ring px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer"
              style={({ isSelected }) => ({
                backgroundColor: isSelected ? "var(--surface)" : "transparent",
                color: isSelected ? "var(--text)" : "var(--text-muted)",
              })}
            >
              English
            </ToggleButton>
            <ToggleButton
              id="tr"
              className="focus-ring px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer"
              style={({ isSelected }) => ({
                backgroundColor: isSelected ? "var(--surface)" : "transparent",
                color: isSelected ? "var(--text)" : "var(--text-muted)",
              })}
            >
              Türkçe
            </ToggleButton>
          </ToggleButtonGroup>
        </div>
      </section>

      {/* Privacy & Local Storage */}
      <section className="card rounded-xl p-5 space-y-3">
        <h2 className="text-sm font-semibold">{t("settings.privacy")}</h2>
        <div className="space-y-2 text-xs" style={{ color: "var(--text-secondary)" }}>
          <p className="flex items-start gap-2">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
            <span>{t("settings.privacyLocal")}</span>
          </p>
          <p className="flex items-start gap-2">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
            <span>{t("settings.privacyNoNet")}</span>
          </p>
        </div>
        <div
          className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2 text-xs"
          style={{
            backgroundColor: "var(--warn-bg)",
            borderColor: "var(--warn-border)",
            color: "var(--warn-fg)",
          }}
        >
          <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{t("settings.privacyCloudWarn")}</span>
        </div>
      </section>

      {/* Advanced & Diagnostics (progressive disclosure) */}
      <details className="card rounded-xl overflow-hidden group">
        <summary className="focus-ring p-5 cursor-pointer flex items-center justify-between gap-4 list-none">
          <div>
            <h2 className="text-sm font-semibold">{t("settings.advanced")}</h2>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              {t("settings.advancedDesc")}
            </p>
          </div>
          <ChevronDown
            className="w-4 h-4 shrink-0 transition-transform group-open:rotate-180"
            style={{ color: "var(--text-muted)" }}
            aria-hidden="true"
          />
        </summary>

        <div className="px-5 pb-5 pt-4 border-t space-y-4" style={{ borderColor: "var(--border)" }}>
          {snapshot ? (
            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-3 text-xs">
              <div>
                <dt style={{ color: "var(--text-muted)" }}>OwlogBrain Core</dt>
                <dd className="mt-0.5 font-mono">v{snapshot.engine_version} ({snapshot.mode})</dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>Bundled Python</dt>
                <dd className="mt-0.5 font-mono">{snapshot.python_version}</dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>SQLite</dt>
                <dd className="mt-0.5 font-mono">
                  {snapshot.sqlite_version} · {snapshot.fts5 && snapshot.fts5vocab ? "FTS5 + fts5vocab" : "Missing FTS5"}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>RPC Protocol</dt>
                <dd className="mt-0.5 font-mono">
                  v{snapshot.protocol_version} ({snapshot.transport})
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>Platform</dt>
                <dd className="mt-0.5 font-mono">
                  {snapshot.os_platform} / {snapshot.arch}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>Runtime Source</dt>
                <dd className="mt-0.5 font-mono">{snapshot.runtime_source}</dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>Memory Home Source</dt>
                <dd className="mt-0.5 font-mono">
                  {snapshot.memory_home_source} ({snapshot.memory_home_exists ? "present" : "not initialized"})
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>Allowlisted RPC Methods</dt>
                <dd className="mt-0.5 font-mono">{snapshot.allowlisted_methods.length} read-only methods</dd>
              </div>
            </dl>
          ) : (
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              {snapshotLoading ? t("engine.connecting") : t("engine.error")}
            </p>
          )}

          <div className="pt-3 border-t flex items-center justify-between gap-3" style={{ borderColor: "var(--border)" }}>
            <div className="flex items-center gap-2">
              <StatusBadge tone={snapshot?.listening_network_ports ? "err" : "ok"}>
                {snapshot?.listening_network_ports ? "Port open" : "0 network ports"}
              </StatusBadge>
              <StatusBadge tone="neutral">
                {snapshot?.writes_enabled ? "Write-capable" : "Read-only IPC"}
              </StatusBadge>
            </div>
            <Button
              isDisabled={busy}
              onPress={onRestartEngine}
              className="focus-ring inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border cursor-pointer disabled:opacity-50"
              style={{
                backgroundColor: "var(--surface-subtle)",
                borderColor: "var(--border-strong)",
                color: "var(--text)",
              }}
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              {t("engine.restart")}
            </Button>
          </div>
        </div>
      </details>
    </div>
  );
}
