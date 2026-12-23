import { useCallback, useEffect, useMemo, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Bot, CheckCircle2, RefreshCw, RotateCcw, ShieldCheck, Webhook, Wrench } from "lucide-react";
import { Button } from "react-aria-components";
import { AgentActionDialog, type AgentDialogRequest } from "../components/AgentActionDialog";
import { StatusBadge } from "../components/StatusBadge";
import { friendlyAgentName, translate, type TranslationKey } from "../i18n";
import type {
  AgentHookStatus,
  DetectedAgent,
  InstructionFileStatus,
  Locale,
  ProjectAgentsResult,
  ProjectSummary,
} from "../types";

interface AgentsViewProps {
  activeProject: ProjectSummary | null;
  fallbackAgents: DetectedAgent[];
  locale: Locale;
  onDataChanged?: () => Promise<void>;
}

const SUPPORTED_HOSTS = new Set(["antigravity", "gemini", "codex", "codex-desktop", "claude", "grok"]);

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

function targetFilesForAgent(agent: DetectedAgent): string[] {
  if (agent.reads !== "none") {
    return agent.reads
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  if (agent.id === "codex-desktop") return ["AGENTS.md"];
  return [];
}

function isAgentEnrolledForProject(agent: DetectedAgent, status: ProjectAgentsResult | null): boolean {
  if (!status || !status.project_id) return false;
  const targets = targetFilesForAgent(agent);
  if (targets.length === 0) return false;
  return targets.every((file) => {
    if (file === "AGENTS.md") return isStubEnrolled(status.agents_md);
    if (file === "CLAUDE.md") return isStubEnrolled(status.claude_md);
    if (file === "GEMINI.md") return isStubEnrolled(status.gemini_md ?? "not rendered");
    return false;
  });
}

function agentFileStatuses(
  agent: DetectedAgent,
  status: ProjectAgentsResult | null
): InstructionFileStatus[] {
  if (!status?.instruction_files) return [];
  const targets = new Set(targetFilesForAgent(agent));
  return status.instruction_files.filter((f) => targets.has(f.filename));
}

function agentHookStatus(agentId: string, status: ProjectAgentsResult | null): AgentHookStatus | null {
  return status?.hook_statuses?.find((h) => h.agent === agentId) ?? null;
}

export function AgentsView({ activeProject, fallbackAgents, locale, onDataChanged }: AgentsViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [projectStatus, setProjectStatus] = useState<ProjectAgentsResult | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [dialogRequest, setDialogRequest] = useState<AgentDialogRequest | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      const res = await invoke<ProjectAgentsResult>("get_project_agents", {
        projectPath: activeProject?.exists ? activeProject.primary_path : null,
      });
      setProjectStatus(res);
    } catch {
      setProjectStatus(null);
    } finally {
      setRefreshing(false);
    }
  }, [activeProject]);

  useEffect(() => {
    void load();
  }, [load]);

  const agents = projectStatus?.agents ?? fallbackAgents;
  const detected = useMemo(() => agents.filter((a) => a.detected), [agents]);
  const absent = useMemo(() => agents.filter((a) => !a.detected), [agents]);
  const canManageProject = Boolean(activeProject?.exists && projectStatus?.project_id);

  const renderAgentRow = (agent: DetectedAgent, idx: number) => {
    const supported = agent.support === "supported" || SUPPORTED_HOSTS.has(agent.id);
    const managedInstructionSupported = SUPPORTED_HOSTS.has(agent.id);
    const enrolled = isAgentEnrolledForProject(agent, projectStatus);
    const fileInfos = agentFileStatuses(agent, projectStatus);
    const needsRepair = fileInfos.some((f) => f.needs_repair);
    const hasBackup = fileInfos.some((f) => f.backup_available);
    const hookInfo = agentHookStatus(agent.id, projectStatus);
    const hookSupported = hookInfo ? hookInfo.supported : agent.hooks_support === "supported";
    const hookManaged = hookInfo?.status === "managed";
    const hookConflict = hookInfo?.status === "conflict";
    const targetFiles = targetFilesForAgent(agent);

    return (
      <li
        key={agent.id}
        className={`px-5 py-4 space-y-2.5 ${idx > 0 ? "border-t" : ""}`}
        style={{ borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <div
              className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 mt-0.5"
              style={{ backgroundColor: "var(--surface-subtle)", color: "var(--text-secondary)" }}
            >
              <Bot className="w-4 h-4" aria-hidden="true" />
            </div>
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[13px] font-semibold">{friendlyAgentName(agent.id)}</span>
                {agent.version && (
                  <span className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                    v{agent.version}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-1.5 flex-wrap">
                <StatusBadge tone={agent.detected ? "neutral" : "neutral"}>
                  {agent.detected ? t("agents.stateDetected") : t("agents.stateNotInstalled")}
                </StatusBadge>
                <StatusBadge tone={supported ? "accent" : "warn"}>
                  {supported ? t("agents.stateSupported") : t("agents.stateManual")}
                </StatusBadge>
                {managedInstructionSupported && (
                  <StatusBadge tone={needsRepair ? "warn" : enrolled ? "ok" : "neutral"}>
                    {needsRepair
                      ? t("agents.stateNeedsRepair")
                      : enrolled
                        ? t("agents.stateEnrolled")
                        : t("agents.stateNotConnected")}
                  </StatusBadge>
                )}
                {agent.id === "antigravity" && (
                  <StatusBadge tone="ok">{t("agents.stateLiveVerifiedMac")}</StatusBadge>
                )}
                {managedInstructionSupported && (
                  <StatusBadge
                    tone={hookConflict ? "warn" : hookManaged ? "ok" : hookSupported ? "neutral" : "neutral"}
                  >
                    {hookConflict
                      ? t("agents.hooksConflict")
                      : hookManaged
                        ? t("agents.hooksActive")
                        : hookSupported
                          ? t("agents.hooksSupported")
                          : t("agents.hooksManual")}
                  </StatusBadge>
                )}
              </div>
            </div>
          </div>

          {canManageProject && managedInstructionSupported && (
            <div className="flex items-center gap-1.5 flex-wrap">
              {needsRepair ? (
                <Button
                  onPress={() =>
                    setDialogRequest({ kind: "integration", agent: agent.id, operation: "repair" })
                  }
                  className="focus-ring inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium cursor-pointer"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  <Wrench className="w-3.5 h-3.5" aria-hidden="true" />
                  {t("agents.repairAction")}
                </Button>
              ) : !enrolled ? (
                <Button
                  onPress={() =>
                    setDialogRequest({ kind: "integration", agent: agent.id, operation: "connect" })
                  }
                  className="focus-ring inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  {t("agents.connectAction")}
                </Button>
              ) : (
                <>
                  <Button
                    onPress={() =>
                      setDialogRequest({ kind: "integration", agent: agent.id, operation: "connect" })
                    }
                    className="focus-ring px-2.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer interactive-row"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  >
                    {t("agents.reviewChanges")}
                  </Button>
                  <Button
                    onPress={() =>
                      setDialogRequest({ kind: "integration", agent: agent.id, operation: "disconnect" })
                    }
                    className="focus-ring px-2.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer interactive-row"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    {t("agents.disconnectAction")}
                  </Button>
                </>
              )}

              {hookSupported && (
                <Button
                  onPress={() =>
                    setDialogRequest({
                      kind: "hook",
                      agent: agent.id,
                      operation: hookManaged || (hookConflict && hookInfo?.rollback_available) ? "disable" : "enable",
                    })
                  }
                  className="focus-ring inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer interactive-row"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  <Webhook className="w-3.5 h-3.5" aria-hidden="true" />
                  {hookManaged || (hookConflict && hookInfo?.rollback_available)
                    ? t("agents.disableHooksAction")
                    : t("agents.enableHooksAction")}
                </Button>
              )}
            </div>
          )}
        </div>

        <details className="pl-11 text-[11px]" style={{ color: "var(--text-muted)" }}>
          <summary className="focus-ring cursor-pointer inline-flex items-center gap-1 rounded">
            {t("agents.advancedDetails")}
          </summary>
          <div className="mt-2 space-y-1.5">
            {(agent.binary || agent.app) && (
              <div className="font-mono break-all">{agent.binary ?? agent.app}</div>
            )}
            {targetFiles.length > 0 && (
              <div>
                Instructions: <span className="font-mono">{targetFiles.join(", ")}</span>
              </div>
            )}
            {agent.skills_dir && agent.skills_dir !== "none" && (
              <div>
                {t("agents.skillsLabel")}: <span className="font-mono">{agent.skills_dir}</span>
                {agent.skills_dir === ".agents/skills" ? ` (${t("agents.skillsShared")})` : ""}
              </div>
            )}
            {hookInfo?.path && (
              <div>
                Hook file: <span className="font-mono">{hookInfo.path}</span>
                {hookInfo.events.length > 0 ? ` (${hookInfo.events.join(", ")})` : ""}
              </div>
            )}
            {hookInfo?.live_verified_note && <div>{hookInfo.live_verified_note}</div>}
            {canManageProject && managedInstructionSupported && hasBackup && (
              <div className="pt-1">
                <Button
                  onPress={() =>
                    setDialogRequest({ kind: "integration", agent: agent.id, operation: "rollback" })
                  }
                  className="focus-ring inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  <RotateCcw className="w-3 h-3" aria-hidden="true" />
                  {t("agents.rollbackAction")}
                </Button>
              </div>
            )}
          </div>
        </details>
      </li>
    );
  };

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
          isDisabled={refreshing}
          onPress={() => void load()}
          className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium border cursor-pointer interactive-row disabled:opacity-50"
          style={{
            backgroundColor: "var(--surface)",
            borderColor: "var(--border)",
            color: "var(--text)",
          }}
        >
          <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
          {t("agents.refreshDetection")}
        </Button>
      </div>

      {bannerMsg && (
        <div
          role="status"
          className="rounded-lg border px-4 py-2.5 flex items-center justify-between gap-3 text-xs"
          style={{
            backgroundColor: "var(--ok-bg)",
            borderColor: "var(--ok-border)",
            color: "var(--ok-fg)",
          }}
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{bannerMsg}</span>
          </div>
          <Button
            onPress={() => setBannerMsg(null)}
            className="focus-ring text-xs underline cursor-pointer"
          >
            OK
          </Button>
        </div>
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

      {!activeProject && (
        <div
          className="rounded-xl border px-5 py-4 text-xs"
          style={{ borderColor: "var(--border)", color: "var(--text-muted)" }}
        >
          {t("agents.selectProjectPrompt")}
        </div>
      )}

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
              <dt className="font-mono text-[11px] flex items-center justify-between gap-1" style={{ color: "var(--text-muted)" }}>
                <span>AGENTS.md</span>
                <span className="font-sans text-[10px]">{t("agents.sharedFileTag")}</span>
              </dt>
              <dd className="mt-0.5 font-medium">{formatStubLabel(projectStatus.agents_md, t)}</dd>
            </div>
            <div className="rounded-lg border px-3 py-2" style={{ borderColor: "var(--border)" }}>
              <dt className="font-mono text-[11px] flex items-center justify-between gap-1" style={{ color: "var(--text-muted)" }}>
                <span>CLAUDE.md</span>
                <span className="font-sans text-[10px]">{t("agents.sharedFileTag")}</span>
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
          <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
            {t("agents.enrollmentDisclaimer")}
          </p>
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
          <ul>{detected.map((agent, idx) => renderAgentRow(agent, idx))}</ul>
        )}
      </section>

      {absent.length > 0 && (
        <details className="card rounded-xl overflow-hidden text-xs">
          <summary
            className="focus-ring cursor-pointer font-medium px-5 py-3.5"
            style={{ color: "var(--text-muted)" }}
          >
            {t("agents.notDetectedGroup")} ({absent.length})
          </summary>
          <div className="border-t" style={{ borderColor: "var(--border)" }}>
            <ul>{absent.map((agent, idx) => renderAgentRow(agent, idx))}</ul>
          </div>
        </details>
      )}

      <AgentActionDialog
        request={dialogRequest}
        activeProject={activeProject}
        locale={locale}
        onClose={() => setDialogRequest(null)}
        onApplied={async (message) => {
          setBannerMsg(message);
          await load();
          if (onDataChanged) await onDataChanged();
        }}
      />
    </div>
  );
}
