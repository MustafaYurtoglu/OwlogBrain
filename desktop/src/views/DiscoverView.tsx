import { useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Compass, GlobeLock, Search, ShieldCheck } from "lucide-react";
import { Button, Switch, ToggleButton, ToggleButtonGroup } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import { PhaseNotice } from "../components/PhaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type { Locale, OfflineDiscoveryResult, ProjectSummary } from "../types";

interface DiscoverViewProps {
  activeProject: ProjectSummary | null;
  locale: Locale;
}

export function DiscoverView({ activeProject, locale }: DiscoverViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [task, setTask] = useState("");
  const [categories, setCategories] = useState<Set<string>>(new Set(["skills", "mcp", "repos"]));
  const [onlineConsentRequested, setOnlineConsentRequested] = useState(false);
  const [result, setResult] = useState<OfflineDiscoveryResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject || !activeProject.exists || !task.trim()) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await invoke<OfflineDiscoveryResult>("run_offline_discovery", {
        projectPath: activeProject.primary_path,
        task: task.trim(),
        categories: Array.from(categories),
      });
      setResult(data);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String((err as { message: unknown }).message) : String(err);
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("discover.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("discover.subtitle")}
          </p>
        </div>
        <StatusBadge tone="ok">
          <GlobeLock className="w-3 h-3" aria-hidden="true" />
          {t("discover.offlineBadge")}
        </StatusBadge>
      </div>

      {!activeProject ? (
        <div className="card rounded-xl p-8 text-center text-xs" style={{ color: "var(--text-muted)" }}>
          {t("project.selectPrompt")}
        </div>
      ) : (
        <>
          <form onSubmit={handleAnalyze} className="card rounded-xl p-5 space-y-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <div
                className="flex-1 min-w-[240px] flex items-center gap-2 px-3 py-2 rounded-lg border"
                style={{ backgroundColor: "var(--bg)", borderColor: "var(--border)" }}
              >
                <Search className="w-4 h-4 shrink-0" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
                <input
                  type="text"
                  aria-label={t("discover.placeholder")}
                  value={task}
                  onChange={(e) => setTask(e.target.value)}
                  placeholder={t("discover.placeholder")}
                  className="w-full bg-transparent text-[13px] outline-none"
                  style={{ color: "var(--text)" }}
                />
              </div>
              <Button
                type="submit"
                isDisabled={loading || !task.trim()}
                className="focus-ring px-4 py-2 rounded-lg text-[13px] font-medium cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
              >
                {t("discover.run")}
              </Button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
              <ToggleButtonGroup
                aria-label="Discovery categories"
                selectionMode="multiple"
                selectedKeys={categories}
                onSelectionChange={(keys) => {
                  const next = new Set(Array.from(keys).map(String));
                  if (next.size > 0) setCategories(next);
                }}
                className="inline-flex rounded-lg p-0.5 border"
                style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
              >
                {(
                  [
                    ["skills", t("discover.catSkills")],
                    ["mcp", t("discover.catMcp")],
                    ["repos", t("discover.catRepos")],
                  ] as const
                ).map(([id, label]) => (
                  <ToggleButton
                    key={id}
                    id={id}
                    className="focus-ring px-3 py-1 text-xs font-medium rounded-md cursor-pointer"
                    style={({ isSelected }) => ({
                      backgroundColor: isSelected ? "var(--surface)" : "transparent",
                      color: isSelected ? "var(--text)" : "var(--text-muted)",
                    })}
                  >
                    {label}
                  </ToggleButton>
                ))}
              </ToggleButtonGroup>

              <Switch
                isSelected={onlineConsentRequested}
                onChange={setOnlineConsentRequested}
                className="focus-ring inline-flex items-center gap-2 text-xs cursor-pointer"
                style={{ color: "var(--text-secondary)" }}
              >
                {({ isSelected }) => (
                  <>
                    <span
                      className="w-8 h-4.5 rounded-full p-0.5 transition-colors inline-flex items-center"
                      style={{
                        backgroundColor: isSelected ? "var(--accent)" : "var(--border-strong)",
                      }}
                    >
                      <span
                        className="w-3.5 h-3.5 rounded-full transition-transform"
                        style={{
                          backgroundColor: "#ffffff",
                          transform: isSelected ? "translateX(14px)" : "translateX(0px)",
                        }}
                      />
                    </span>
                    <span>{t("discover.onlineToggle")}</span>
                  </>
                )}
              </Switch>
            </div>
          </form>

          {onlineConsentRequested && (
            <PhaseNotice
              title={t("discover.onlineToggle")}
              body={t("discover.onlineConsentNote")}
              onDismiss={() => setOnlineConsentRequested(false)}
            />
          )}

          {errorMsg && (
            <div
              role="alert"
              className="rounded-lg border px-4 py-3 text-xs"
              style={{ backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-fg)" }}
            >
              {errorMsg}
            </div>
          )}

          {result ? (
            <section className="card rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold inline-flex items-center gap-2">
                  <Compass className="w-4 h-4" style={{ color: "var(--accent)" }} aria-hidden="true" />
                  {t("discover.resultHeading")}
                </h2>
                <StatusBadge tone="neutral">
                  {result.report.intent ?? "local analysis"} · online=false
                </StatusBadge>
              </div>

              <pre
                className="p-3.5 rounded-lg border text-xs font-mono whitespace-pre-wrap leading-relaxed"
                style={{
                  backgroundColor: "var(--surface-subtle)",
                  borderColor: "var(--border)",
                  color: "var(--text)",
                }}
              >
                {result.text}
              </pre>
            </section>
          ) : (
            <section className="card rounded-xl p-8 text-center space-y-2.5">
              <div className="flex justify-center">
                <BrandMark size={40} />
              </div>
              <h2 className="text-sm font-semibold">{t("discover.emptyTitle")}</h2>
              <p className="text-xs max-w-lg mx-auto leading-relaxed" style={{ color: "var(--text-muted)" }}>
                {t("discover.emptyBody")}
              </p>
            </section>
          )}

          <div
            className="rounded-lg border px-4 py-2.5 flex items-center gap-2 text-xs"
            style={{
              backgroundColor: "var(--surface-subtle)",
              borderColor: "var(--border)",
              color: "var(--text-muted)",
            }}
          >
            <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
            <span>{t("discover.securityNote")}</span>
          </div>
        </>
      )}
    </div>
  );
}
