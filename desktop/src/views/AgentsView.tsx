import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Bot, CheckCircle2, RefreshCw, RotateCcw, ShieldCheck, Webhook, Wrench } from "lucide-react";
import { Button } from "react-aria-components";
import type { AgentDialogRequest } from "../components/AgentActionDialog";
import type { SkillDialogRequest } from "../components/SkillLifecycleDialog";
import { StatusBadge } from "../components/StatusBadge";

const AgentActionDialog = lazy(() =>
  import("../components/AgentActionDialog").then((m) => ({ default: m.AgentActionDialog }))
);
const SkillLifecycleDialog = lazy(() =>
  import("../components/SkillLifecycleDialog").then((m) => ({ default: m.SkillLifecycleDialog }))
);
import { friendlyAgentName, localizeAgentBackendMessage, translate, type TranslationKey } from "../i18n";
import type {
  AgentHookStatus,
  DetectedAgent,
  InstructionFileStatus,
  Locale,
  ProjectAgentsResult,
  ProjectSummary,
  SkillsListResult,
  SkillsVerifyResult,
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
    const unit = t("agents.charsUnit");
    return chars <= 1600
      ? `${t("projects.enrolled")} (${chars} ${unit})`
      : `${t("projects.attention")} (${chars} ${unit})`;
  }
  if (state === "ok") return t("projects.enrolled");
  if (state === "not rendered") return t("projects.notEnrolled");
  if (state === "missing markers") return t("agents.missingMarkers");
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
  const [skillsData, setSkillsData] = useState<SkillsListResult | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [dialogRequest, setDialogRequest] = useState<AgentDialogRequest | null>(null);
  const [skillDialogReq, setSkillDialogReq] = useState<SkillDialogRequest | null>(null);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      const projPath = activeProject?.exists ? activeProject.primary_path : null;
      const res = await invoke<ProjectAgentsResult>("get_project_agents", {
        projectPath: projPath,
      });
      setProjectStatus(res);
      if (projPath && res.project_id) {
        try {
          const skills = await invoke<SkillsListResult>("list_project_skills", {
            projectPath: projPath,
          });
          setSkillsData(Array.isArray(skills?.installed) ? skills : null);
        } catch {
          setSkillsData(null);
        }
      } else {
        setSkillsData(null);
      }
    } catch {
      setProjectStatus(null);
      setSkillsData(null);
    } finally {
      setRefreshing(false);
    }
  }, [activeProject]);

  const handleVerifySkills = async () => {
    if (!activeProject?.exists) return;
    try {
      const res = await invoke<SkillsVerifyResult>("verify_project_skills", {
        projectPath: activeProject.primary_path,
      });
      setBannerMsg(res.all_verified ? t("skills.verifyAllPassed") : t("skills.verifyMismatchFound"));
      await load();
    } catch {
      setBannerMsg(t("skills.verifyMismatchFound"));
    }
  };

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
                  <StatusBadge tone={agent.version === "1.6.3" ? "ok" : "neutral"}>
                    {agent.version === "1.6.3"
                      ? t("agents.stateLiveVerifiedMac")
                      : t("agents.stateLiveVerifiedOlderMac")}
                  </StatusBadge>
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
            {hookInfo?.live_verified_note && (
              <div>{localizeAgentBackendMessage(locale, hookInfo.live_verified_note)}</div>
            )}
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
                projectStatus.integration === "applied"
                  ? "ok"
                  : projectStatus.integration === "partial"
                    ? "accent"
                    : projectStatus.integration === "blocked" || projectStatus.integration === "unmanaged"
                      ? "warn"
                      : "neutral"
              }
            >
              {projectStatus.integration === "applied"
                ? t("projects.assistantsConnected")
                : projectStatus.integration === "partial"
                  ? t("agents.statePartiallyConnected")
                  : projectStatus.integration === "blocked" || projectStatus.integration === "unmanaged"
                    ? t("projects.attention")
                    : t("projects.assistantsNotConnected")}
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

      {canManageProject && skillsData && (
        <section className="card rounded-xl overflow-hidden">
          <div
            className="px-5 py-3 border-b flex flex-wrap items-center justify-between gap-2"
            style={{ borderColor: "var(--border)" }}
          >
            <div>
              <h2 className="text-sm font-semibold">{t("skills.sectionTitle")}</h2>
              <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                {skillsData.note}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {skillsData.installed.length > 0 && (
                <Button
                  onPress={() => void handleVerifySkills()}
                  className="focus-ring px-2.5 py-1.5 rounded-lg border text-xs font-medium cursor-pointer interactive-row"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  {t("skills.verifyAll")}
                </Button>
              )}
              <Button
                onPress={() => setSkillDialogReq({ kind: "quarantine" })}
                className="focus-ring px-2.5 py-1.5 rounded-lg border text-xs font-medium cursor-pointer interactive-row"
                style={{
                  backgroundColor: "var(--surface)",
                  borderColor: "var(--border)",
                  color: "var(--text)",
                }}
              >
                {t("discover.quarantinePinnedBtn")}
              </Button>
            </div>
          </div>

          {skillsData.installed.length === 0 ? (
            <p className="px-5 py-5 text-xs" style={{ color: "var(--text-muted)" }}>
              {t("skills.empty")}
            </p>
          ) : (
            <ul>
              {skillsData.installed.map((skill, idx) => (
                <li
                  key={skill.destination}
                  className={`px-5 py-3.5 space-y-2 ${idx > 0 ? "border-t" : ""}`}
                  style={{ borderColor: "var(--border)" }}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[13px] font-semibold">{skill.name}</span>
                        <StatusBadge tone={skill.integrity_match ? "ok" : "warn"}>
                          {skill.integrity_match ? t("skills.verifiedOk") : t("skills.modifiedWarn")}
                        </StatusBadge>
                        {skill.shared_destination && (
                          <StatusBadge tone="neutral">{t("skills.sharedOwnersLabel")}</StatusBadge>
                        )}
                      </div>
                      <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                        {skill.repository}@{skill.commit_sha.slice(0, 12)} · {skill.destination}
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        {skill.owners.map((owner) => (
                          <StatusBadge key={owner} tone="accent">
                            {friendlyAgentName(owner)}
                          </StatusBadge>
                        ))}
                        {skill.installed_at && (
                          <span className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                            {skill.installed_at.slice(0, 10)}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 flex-wrap">
                      <Button
                        onPress={() =>
                          setSkillDialogReq({
                            kind: "quarantine",
                            repository: skill.repository,
                            commitSha: "",
                            skillPath: skill.skill_path,
                          })
                        }
                        className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                        style={{
                          backgroundColor: "var(--surface)",
                          borderColor: "var(--border)",
                          color: "var(--text)",
                        }}
                      >
                        {t("skills.reviewUpdate")}
                      </Button>
                      {skill.rollback_allowed && (
                        <Button
                          onPress={() =>
                            setSkillDialogReq({
                              kind: "manage",
                              destination: skill.destination,
                              operation: "rollback",
                            })
                          }
                          className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                          style={{
                            backgroundColor: "var(--surface)",
                            borderColor: "var(--border)",
                            color: "var(--text)",
                          }}
                        >
                          {t("skills.rollbackAction")}
                        </Button>
                      )}
                      {skill.owners.length > 1 ? (
                        skill.owners.map((owner) => (
                          <Button
                            key={owner}
                            onPress={() =>
                              setSkillDialogReq({
                                kind: "manage",
                                destination: skill.destination,
                                operation: "remove",
                                agent: owner,
                              })
                            }
                            className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                            style={{
                              backgroundColor: "var(--surface)",
                              borderColor: "var(--border)",
                              color: "var(--text-secondary)",
                            }}
                          >
                            {t("skills.detachAction")} {friendlyAgentName(owner)}
                          </Button>
                        ))
                      ) : (
                        <Button
                          onPress={() =>
                            setSkillDialogReq({
                              kind: "manage",
                              destination: skill.destination,
                              operation: "remove",
                              agent: skill.owners[0],
                            })
                          }
                          className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row"
                          style={{
                            backgroundColor: "var(--surface)",
                            borderColor: "var(--border)",
                            color: "var(--text-secondary)",
                          }}
                        >
                          {t("skills.removeAction")}
                        </Button>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {skillsData.quarantined.length > 0 && (
            <div className="border-t px-5 py-3 space-y-2" style={{ borderColor: "var(--border)" }}>
              <h3 className="text-xs font-semibold" style={{ color: "var(--text-muted)" }}>
                {t("skills.quarantinedTitle")} ({skillsData.quarantined.length})
              </h3>
              <ul className="space-y-1.5">
                {skillsData.quarantined.map((q) => (
                  <li
                    key={q.digest}
                    className="rounded-lg border px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                  >
                    <div>
                      <span className="font-medium">{q.name}</span>{" "}
                      <span className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                        {q.repository}@{q.commit_sha.slice(0, 12)}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge tone={q.install_allowed ? "ok" : "warn"}>
                        {q.tampered ? "Tampered" : q.install_allowed ? q.license_name : "Blocked"}
                      </StatusBadge>
                      {!q.tampered && (
                        <Button
                          onPress={() => setSkillDialogReq({ kind: "inspect", digest: q.digest })}
                          className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer"
                          style={{
                            backgroundColor: "var(--surface)",
                            borderColor: "var(--border)",
                            color: "var(--text)",
                          }}
                        >
                          {t("skills.inspectAction")}
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {dialogRequest && (
        <Suspense fallback={null}>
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
        </Suspense>
      )}

      {skillDialogReq && (
        <Suspense fallback={null}>
          <SkillLifecycleDialog
            request={skillDialogReq}
            activeProject={activeProject}
            locale={locale}
            onClose={() => setSkillDialogReq(null)}
            onCompleted={async (message) => {
              setBannerMsg(message);
              await load();
              if (onDataChanged) await onDataChanged();
            }}
          />
        </Suspense>
      )}
    </div>
  );
}
