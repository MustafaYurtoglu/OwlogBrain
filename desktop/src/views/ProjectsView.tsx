import { useState } from "react";
import { Check, FolderGit2, FolderPlus, GitBranch, History, Brain, Bot } from "lucide-react";
import { Button } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import { PhaseNotice } from "../components/PhaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type { Locale, ProjectSummary } from "../types";

interface ProjectsViewProps {
  projects: ProjectSummary[];
  activeProjectId: string | null;
  onSelectProject: (project: ProjectSummary) => void;
  loading: boolean;
  locale: Locale;
}

export function ProjectsView({
  projects,
  activeProjectId,
  onSelectProject,
  loading,
  locale,
}: ProjectsViewProps) {
  const [showAddNotice, setShowAddNotice] = useState(false);
  const t = (k: TranslationKey) => translate(locale, k);

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("projects.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("projects.subtitle")}
          </p>
        </div>
        <Button
          onPress={() => setShowAddNotice((v) => !v)}
          className="focus-ring inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer"
          style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
        >
          <FolderPlus className="w-4 h-4" aria-hidden="true" />
          {t("projects.add")}
        </Button>
      </div>

      {showAddNotice && (
        <PhaseNotice
          title={t("projects.addDeferredTitle")}
          body={t("projects.addDeferredBody")}
          onDismiss={() => setShowAddNotice(false)}
        />
      )}

      {loading && projects.length === 0 ? (
        <div
          aria-busy="true"
          className="card rounded-xl p-8 text-[13px]"
          style={{ color: "var(--text-muted)" }}
        >
          {t("engine.connecting")}
        </div>
      ) : projects.length === 0 ? (
        <section className="card rounded-xl p-8 max-w-xl space-y-4">
          <div className="flex items-center gap-3.5">
            <BrandMark size={44} />
            <h2 className="text-base font-semibold tracking-tight">{t("projects.emptyTitle")}</h2>
          </div>
          <p className="text-[13px] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
            {t("projects.emptyBody")}
          </p>
          <p
            className="text-xs leading-relaxed rounded-lg border px-3.5 py-2.5"
            style={{
              backgroundColor: "var(--surface-subtle)",
              borderColor: "var(--border)",
              color: "var(--text-muted)",
            }}
          >
            {t("projects.emptyActionNote")}
          </p>
        </section>
      ) : (
        <ul className="space-y-2.5" aria-label={t("projects.title")}>
          {projects.map((project) => {
            const isSelected = project.project_id === activeProjectId;
            const cpTone =
              project.checkpoint_status === "current"
                ? "ok"
                : project.checkpoint_status === "stale"
                ? "warn"
                : "neutral";
            const cpLabel =
              project.checkpoint_status === "current"
                ? t("checkpoints.current")
                : project.checkpoint_status === "stale"
                ? t("checkpoints.stale")
                : t("checkpoints.absent");
            const integrationTone =
              project.integration === "applied"
                ? "ok"
                : project.integration === "attention"
                ? "warn"
                : "neutral";
            const integrationLabel =
              project.integration === "applied"
                ? t("projects.enrolled")
                : project.integration === "attention"
                ? t("projects.attention")
                : t("projects.notEnrolled");

            return (
              <li key={project.project_id}>
                <Button
                  onPress={() => onSelectProject(project)}
                  aria-pressed={isSelected}
                  className="focus-ring card w-full text-left rounded-xl p-4 cursor-pointer interactive-row block"
                  style={{
                    borderColor: isSelected ? "var(--accent)" : "var(--border)",
                  }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0">
                      <div
                        className="w-9 h-9 rounded-lg flex items-center justify-center shrink-0 mt-0.5"
                        style={{
                          backgroundColor: isSelected ? "var(--accent-soft)" : "var(--surface-subtle)",
                          color: isSelected ? "var(--accent)" : "var(--text-muted)",
                        }}
                      >
                        <FolderGit2 className="w-4 h-4" aria-hidden="true" />
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-[14px] font-semibold tracking-tight">{project.name}</span>
                          {isSelected && (
                            <StatusBadge tone="accent">
                              <Check className="w-3 h-3" aria-hidden="true" />
                              {t("projects.selected")}
                            </StatusBadge>
                          )}
                          {!project.exists && (
                            <StatusBadge tone="err">{t("projects.missingDir")}</StatusBadge>
                          )}
                        </div>
                        <p
                          className="text-xs font-mono truncate mt-0.5 max-w-xl"
                          style={{ color: "var(--text-muted)" }}
                          title={project.primary_path}
                        >
                          {project.primary_path}
                        </p>
                        {project.origin && (
                          <p
                            className="text-[11px] flex items-center gap-1 mt-1 truncate max-w-lg"
                            style={{ color: "var(--text-muted)" }}
                          >
                            <GitBranch className="w-3 h-3 shrink-0" aria-hidden="true" />
                            <span className="truncate">{project.origin}</span>
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 flex-wrap">
                      <StatusBadge tone={integrationTone}>
                        <Bot className="w-3 h-3" aria-hidden="true" />
                        {integrationLabel}
                      </StatusBadge>
                      <StatusBadge tone={cpTone}>
                        <History className="w-3 h-3" aria-hidden="true" />
                        {project.checkpoint_phase
                          ? `${cpLabel} · ${project.checkpoint_phase}`
                          : cpLabel}
                      </StatusBadge>
                    </div>
                  </div>

                  <div
                    className="mt-3 pt-3 border-t flex flex-wrap items-center justify-between gap-3 text-xs"
                    style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Brain className="w-3.5 h-3.5" style={{ color: "var(--text-muted)" }} aria-hidden="true" />
                      <span>
                        {project.confirmed_memories} {t("projects.confirmedShort")}
                        {project.observed_memories > 0
                          ? ` · ${project.observed_memories} ${t("projects.observedShort")}`
                          : ""}
                      </span>
                    </span>
                    {project.checkpoint_task && (
                      <span className="truncate max-w-md" style={{ color: "var(--text-muted)" }}>
                        {project.checkpoint_task}
                      </span>
                    )}
                  </div>
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
