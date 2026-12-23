import { useCallback, useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { BookmarkPlus, Check, Copy, GitBranch, History } from "lucide-react";
import { Button } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import { PhaseNotice } from "../components/PhaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type { CheckpointsBundleResult, Locale, ProjectSummary } from "../types";

interface CheckpointsViewProps {
  activeProject: ProjectSummary | null;
  locale: Locale;
}

export function CheckpointsView({ activeProject, locale }: CheckpointsViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [bundle, setBundle] = useState<CheckpointsBundleResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [showSaveNotice, setShowSaveNotice] = useState(false);

  const load = useCallback(async () => {
    if (!activeProject || !activeProject.exists) {
      setBundle(null);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await invoke<CheckpointsBundleResult>("get_checkpoints", {
        projectPath: activeProject.primary_path,
        includeObserved: true,
      });
      setBundle(data);
    } catch (err) {
      const msg = typeof err === "object" && err && "message" in err ? String((err as { message: unknown }).message) : String(err);
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  }, [activeProject]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCopy = async () => {
    if (!bundle?.resume_text) return;
    try {
      await navigator.clipboard.writeText(bundle.resume_text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API unavailable in restricted test env
    }
  };

  if (!activeProject) {
    return (
      <div className="max-w-4xl mx-auto">
        <div className="card rounded-xl p-8 text-center space-y-2">
          <h1 className="text-base font-semibold">{t("checkpoints.title")}</h1>
          <p className="text-xs" style={{ color: "var(--text-muted)" }}>
            {t("project.selectPrompt")}
          </p>
        </div>
      </div>
    );
  }

  const latest = bundle?.latest;
  const status = latest?.status ?? "absent";
  const statusTone = status === "current" ? "ok" : status === "stale" ? "warn" : "neutral";
  const statusLabel =
    status === "current"
      ? t("checkpoints.current")
      : status === "stale"
      ? t("checkpoints.stale")
      : t("checkpoints.absent");
  const historyRows = bundle?.history?.checkpoints ?? [];

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight">{t("checkpoints.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("checkpoints.subtitle")}
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {status !== "absent" && bundle?.resume_text && (
            <Button
              onPress={() => void handleCopy()}
              className="focus-ring inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-[13px] font-medium border cursor-pointer"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text)",
              }}
            >
              {copied ? (
                <Check className="w-4 h-4" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
              ) : (
                <Copy className="w-4 h-4" aria-hidden="true" />
              )}
              {copied ? t("checkpoints.copied") : t("checkpoints.copyHandoff")}
            </Button>
          )}
          <Button
            onPress={() => setShowSaveNotice((v) => !v)}
            className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer"
            style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
          >
            <BookmarkPlus className="w-4 h-4" aria-hidden="true" />
            {t("checkpoints.save")}
          </Button>
        </div>
      </div>

      {showSaveNotice && (
        <PhaseNotice
          title={t("checkpoints.save")}
          body={t("checkpoints.saveDeferred")}
          onDismiss={() => setShowSaveNotice(false)}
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

      {loading && !bundle ? (
        <div aria-busy="true" className="card rounded-xl p-6 text-xs" style={{ color: "var(--text-muted)" }}>
          {t("engine.connecting")}
        </div>
      ) : status === "absent" ? (
        <section className="card rounded-xl p-8 text-center space-y-2.5">
          <div className="flex justify-center">
            <BrandMark size={40} />
          </div>
          <h2 className="text-sm font-semibold">{t("checkpoints.emptyTitle")}</h2>
          <p className="text-xs max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
            {t("checkpoints.emptyBody")}
          </p>
        </section>
      ) : (
        <>
          <section className="card rounded-xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <h2 className="text-sm font-semibold">{t("checkpoints.latestHeading")}</h2>
                <StatusBadge tone={statusTone}>{statusLabel}</StatusBadge>
              </div>
              {latest?.checkpoint_id && (
                <span className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                  {latest.checkpoint_id}
                </span>
              )}
            </div>

            {latest?.reasons && latest.reasons.length > 0 && (
              <div
                className="rounded-lg border px-3.5 py-2.5 text-xs space-y-1"
                style={{
                  backgroundColor: "var(--warn-bg)",
                  borderColor: "var(--warn-border)",
                  color: "var(--warn-fg)",
                }}
              >
                <p className="font-medium">{t("checkpoints.stalenessNote")}</p>
                <ul className="list-disc pl-4 space-y-0.5">
                  {latest.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            )}

            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
              <div>
                <dt style={{ color: "var(--text-muted)" }}>{t("checkpoints.phase")}</dt>
                <dd className="mt-1 font-medium">{latest?.phase || "—"}</dd>
              </div>
              <div>
                <dt style={{ color: "var(--text-muted)" }}>{t("checkpoints.git")}</dt>
                <dd className="mt-1 font-mono inline-flex items-center gap-1.5">
                  <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>
                    {latest?.git?.branch ?? "—"} · {latest?.git?.commit ? latest.git.commit.slice(0, 7) : "—"} (
                    {latest?.git?.status ?? "unknown"})
                  </span>
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt style={{ color: "var(--text-muted)" }}>{t("checkpoints.task")}</dt>
                <dd className="mt-1 text-[13px] font-medium">{latest?.current_task || "—"}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt style={{ color: "var(--text-muted)" }}>{t("checkpoints.nextAction")}</dt>
                <dd className="mt-1 leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                  {latest?.next_action || "—"}
                </dd>
              </div>
            </dl>

            {latest?.completed && latest.completed.length > 0 && (
              <div className="pt-3 border-t space-y-1.5" style={{ borderColor: "var(--border)" }}>
                <h3 className="text-[11px] font-medium uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                  {t("checkpoints.completed")}
                </h3>
                <ul className="space-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                  {latest.completed.map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <Check className="w-3.5 h-3.5 shrink-0 mt-0.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {latest?.pending_decisions && latest.pending_decisions.length > 0 && (
              <div className="pt-3 border-t space-y-1.5" style={{ borderColor: "var(--border)" }}>
                <h3 className="text-[11px] font-medium uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                  {t("checkpoints.pending")}
                </h3>
                <ul className="list-disc pl-4 space-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                  {latest.pending_decisions.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {historyRows.length > 0 && (
            <section className="card rounded-xl overflow-hidden">
              <div
                className="px-5 py-3 border-b flex items-center justify-between"
                style={{ borderColor: "var(--border)" }}
              >
                <h2 className="text-sm font-semibold inline-flex items-center gap-2">
                  <History className="w-4 h-4" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
                  {t("checkpoints.historyHeading")}
                </h2>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                  {historyRows.length}
                </span>
              </div>
              <ul>
                {historyRows.map((row, idx) => (
                  <li
                    key={row.checkpoint_id}
                    className={`px-5 py-3 flex flex-wrap items-center justify-between gap-3 text-xs ${idx > 0 ? "border-t" : ""}`}
                    style={{ borderColor: "var(--border)" }}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-medium">
                          {row.phase ? `Phase ${row.phase}` : row.checkpoint_id}
                        </span>
                        {row.current && <StatusBadge tone="accent">{t("checkpoints.current")}</StatusBadge>}
                      </div>
                      {row.current_task && (
                        <p className="truncate max-w-xl mt-0.5" style={{ color: "var(--text-muted)" }}>
                          {row.current_task}
                        </p>
                      )}
                    </div>
                    <span className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                      {row.created_at ? row.created_at.slice(0, 16).replace("T", " ") : row.checkpoint_id}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {bundle?.resume_text && (
            <details className="card rounded-xl px-5 py-3.5 text-xs">
              <summary className="focus-ring cursor-pointer font-medium rounded">
                {t("checkpoints.handoffHeading")}
              </summary>
              <pre
                className="mt-3 p-3 rounded-lg border text-[11px] font-mono whitespace-pre-wrap overflow-x-auto"
                style={{
                  backgroundColor: "var(--surface-subtle)",
                  borderColor: "var(--border)",
                  color: "var(--text-secondary)",
                }}
              >
                {bundle.resume_text}
              </pre>
            </details>
          )}
        </>
      )}
    </div>
  );
}
