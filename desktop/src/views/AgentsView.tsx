import { useCallback, useEffect, useMemo, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Bot, Link2, ShieldCheck } from "lucide-react";
import { Button } from "react-aria-components";
import { PhaseNotice } from "../components/PhaseNotice";
import { StatusBadge } from "../components/StatusBadge";
import { friendlyAgentName, translate, type TranslationKey } from "../i18n";
import type { DetectedAgent, Locale, ProjectAgentsResult, ProjectSummary } from "../types";

interface AgentsViewProps {
  activeProject: ProjectSummary | null;
  fallbackAgents: DetectedAgent[];
  locale: Locale;
}

function isStubEnrolled(state: string): boolean {
  if (state === "ok") return true;
  return /^\d+$/.test(state) && Number(state) <= 1600;
}

function formatStubLabel(state: string, t: (k: TranslationKey) => string): string {
  if (/^\d+$/.test(state)) {
    const chars = Number(state);
    return chars <= 1600 ? `${t("projects.enrolled")} (${chars} chars)` : `${t("projects.attention")} (${chars} chars)`;
  }
  if (state === "ok") return t("projects.enrolled");
  if (state === "not rendered") return t("projects.notEnrolled");
  return state;
}

function formatHooksLabel(raw: string, t: (k: TranslationKey) => string): string {
  const lowered = raw.toLowerCase();
  if (
    lowered === "not installed" ||
    lowered === "not inspected" ||
    !lowered.split(",").some((part) => !part.includes("unavailable") && !part.includes("absent"))
  ) {
    return t("projects.notEnrolled");
  }
  return raw;
}

function isAgentEnrolledForProject(agent: DetectedAgent, status: ProjectAgentsResult | null): boolean {
  if (!status || !status.project_id) return false;
  if (agent.reads === "none") return false;
  const targets = agent.reads.split(",").map((s) => s.trim());
  const checks = targets.map((file) => {
    if (file === "AGENTS.md") return isStubEnrolled(status.agents_md);
    if (file === "CLAUDE.md") return isStubEnrolled(status.claude_md);
    if (file === "GEMINI.md") return isStubEnrolled(status.gemini_md ?? "not rendered");
    return false;
  });
  return checks.length > 0 && checks.every(Boolean);
}

function formatSkillsNote(agent: DetectedAgent, t: (k: TranslationKey) => string): string | null {
  if (!agent.skills_dir || agent.skills_dir === "none") return null;
  const shared = agent.skills_dir === ".agents/skills" ? ` (${t("agents.skillsShared")})` : "";
  return `${t("agents.skillsLabel")}: ${agent.skills_dir}${shared}`;
}

export function AgentsView({ activeProject, fallbackAgents, locale }: AgentsViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [projectStatus, setProjectStatus] = useState<ProjectAgentsResult | null>(null);
  const [showConnectNotice, setShowConnectNotice] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await invoke<ProjectAgentsResult>("get_project_agents", {
        projectPath: activeProject?.exists ? activeProject.primary_path : null,
      });
      setProjectStatus(res);
    } catch {
      setProjectStatus(null);
    }
  }, [activeProject]);

  useEffect(() => {
    void load();
  }, [load]);

  const agents = projectStatus?.agents ?? fallbackAgents;
  const detected = useMemo(() => agents.filter((a) => a.detected), [agents]);
  const absent = useMemo(() => agents.filter((a) => !a.detected), [agents]);

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("agents.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("agents.subtitle")}
          </p>
        </div>
        <Button
          onPress={() => setShowConnectNotice((v) => !v)}
          className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium border cursor-pointer"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
            color: "var(--text)",
          }}
        >
          <Link2 className="w-4 h-4" aria-hidden="true" />
          {t("agents.connectAction")}
        </Button>
      </div>

      {showConnectNotice && (
        <PhaseNotice
          title={t("agents.connectAction")}
          body={t("agents.connectDeferred")}
          onDismiss={() => setShowConnectNotice(false)}
        />
      )}

      <div
        className="rounded-lg border px-4 py-2.5 flex items-center gap-2 text-xs"
        style={{
          backgroundColor: "var(--surface-subtle)",
          borderColor: "var(--border)",
          color: "var(--text-secondary)",
        }}
      >
        <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
        <span>{t("agents.neverExecuted")}</span>
      </div>

      {activeProject && projectStatus && (
        <section className="card rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {t("agents.projectIntegration")} · {activeProject.name}
            </h2>
            <StatusBadge
              tone={
                projectStatus.integration === "applied" || projectStatus.integration === "partial"
                  ? "ok"
                  : projectStatus.integration === "blocked" || projectStatus.integration === "unmanaged"
                    ? "warn"
                    : "neutral"
              }
            >
              {projectStatus.integration === "applied" || projectStatus.integration === "partial"
                ? t("projects.enrolled")
                : projectStatus.integration === "blocked" || projectStatus.integration === "unmanaged"
                  ? t("projects.attention")
                  : t("projects.notEnrolled")}
            </StatusBadge>
          </div>
          <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
              <dt className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                AGENTS.md
              </dt>
              <dd className="mt-0.5 font-medium">{formatStubLabel(projectStatus.agents_md, t)}</dd>
            </div>
            <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
              <dt className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                CLAUDE.md
              </dt>
              <dd className="mt-0.5 font-medium">{formatStubLabel(projectStatus.claude_md, t)}</dd>
            </div>
            <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
              <dt className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                GEMINI.md
              </dt>
              <dd className="mt-0.5 font-medium">
                {formatStubLabel(projectStatus.gemini_md ?? "not rendered", t)}
              </dd>
            </div>
            <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
              <dt className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                {t("agents.hooksLabel")}
              </dt>
              <dd className="mt-0.5 font-medium">{formatHooksLabel(projectStatus.hooks, t)}</dd>
            </div>
          </dl>
        </section>
      )}

      <section className="card rounded-xl overflow-hidden">
        <div
          className="px-5 py-3 border-b flex items-center justify-between"
          style={{ borderColor: "var(--border)" }}
        >
          <h2 className="text-sm font-semibold">{t("agents.detectedGroup")}</h2>
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>
            {detected.length}
          </span>
        </div>

        {detected.length === 0 ? (
          <p className="px-5 py-6 text-xs" style={{ color: "var(--text-muted)" }}>
            No supported or external local coding agents were found on this machine.
          </p>
        ) : (
          <ul>
            {detected.map((agent, idx) => {
              const supported = agent.support === "supported";
              const enrolled = isAgentEnrolledForProject(agent, projectStatus);
              const hooksSupported = agent.hooks_support === "supported";
              const skillsNote = formatSkillsNote(agent, t);
              return (
                <li
                  key={agent.id}
                  className={`px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 ${idx > 0 ? "border-t" : ""}`}
                  style={{ borderColor: "var(--border)" }}
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <div
                      className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 mt-0.5"
                      style={{ backgroundColor: "var(--surface-subtle)", color: "var(--text-secondary)" }}
                    >
                      <Bot className="w-4 h-4" aria-hidden="true" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-[13px] font-medium">{friendlyAgentName(agent.id)}</span>
                        {agent.version && (
                          <span className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                            v{agent.version}
                          </span>
                        )}
                      </div>
                      <div
                        className="text-[11px] font-mono truncate max-w-md mt-0.5"
                        style={{ color: "var(--text-muted)" }}
                      >
                        {agent.binary ?? agent.app ?? "present"}
                        {agent.reads !== "none" ? ` · ${agent.reads}` : ""}
                      </div>
                      {skillsNote && (
                        <div className="text-[11px] mt-0.5" style={{ color: "var(--text-muted)" }}>
                          {skillsNote}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Explicitly separate Installed, Supported, Connected, and Hook states */}
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <StatusBadge tone="neutral">{t("agents.stateDetected")}</StatusBadge>
                    <StatusBadge tone={supported ? "accent" : "warn"}>
                      {supported ? t("agents.stateSupported") : t("agents.stateManual")}
                    </StatusBadge>
                    <StatusBadge tone={enrolled ? "ok" : "neutral"}>
                      {enrolled ? t("agents.stateEnrolled") : t("agents.stateNotConnected")}
                    </StatusBadge>
                    {supported && (
                      <StatusBadge tone={hooksSupported ? "ok" : "neutral"}>
                        {hooksSupported ? t("agents.hooksSupported") : t("agents.hooksManual")}
                      </StatusBadge>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {absent.length > 0 && (
        <details className="card rounded-xl px-5 py-3.5 text-xs">
          <summary className="focus-ring cursor-pointer font-medium rounded" style={{ color: "var(--text-muted)" }}>
            {t("agents.notDetectedGroup")} ({absent.length})
          </summary>
          <div className="mt-3 flex flex-wrap gap-2">
            {absent.map((agent) => {
              const supported = agent.support === "supported";
              const skills = agent.skills_dir && agent.skills_dir !== "none" ? ` · ${agent.skills_dir}` : "";
              const hooks = supported
                ? ` · ${agent.hooks_support === "supported" ? t("agents.hooksSupported") : t("agents.hooksManual")}`
                : "";
              return (
                <StatusBadge key={agent.id} tone={supported ? "accent" : "neutral"}>
                  {friendlyAgentName(agent.id)}
                  {supported ? ` · ${t("agents.stateSupported")}${hooks}${skills}` : ""}
                </StatusBadge>
              );
            })}
          </div>
        </details>
      )}
    </div>
  );
}
