import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  AlertTriangle,
  Compass,
  FolderGit2,
  Globe,
  GlobeLock,
  Search,
  Server,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { Button, ToggleButton, ToggleButtonGroup } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import type { OnlineConsentModalData } from "../components/OnlineConsentDialog";
import type { SkillDialogRequest } from "../components/SkillLifecycleDialog";
import { StatusBadge } from "../components/StatusBadge";

const OnlineConsentDialog = lazy(() =>
  import("../components/OnlineConsentDialog").then((m) => ({ default: m.OnlineConsentDialog }))
);
const SkillLifecycleDialog = lazy(() =>
  import("../components/SkillLifecycleDialog").then((m) => ({ default: m.SkillLifecycleDialog }))
);
import { friendlyAgentName, translate, type TranslationKey } from "../i18n";
import type {
  DiscoveryRecommendation,
  Locale,
  McpInspectPreview,
  McpInspectResult,
  McpOverviewResult,
  OfflineDiscoveryResult,
  OnlineDiscoveryPreview,
  ProjectSummary,
  RepoInspectPreview,
  RepoInspectResult,
} from "../types";

interface DiscoverViewProps {
  activeProject: ProjectSummary | null;
  locale: Locale;
}

type DiscoverSubTab = "recommend" | "mcp" | "repos";
type DiscoveryProfile = "quick" | "standard" | "deep";

type PendingConsent =
  | { kind: "discover"; preview: OnlineDiscoveryPreview; task: string; categories: string[]; profile: DiscoveryProfile }
  | { kind: "mcp"; preview: McpInspectPreview }
  | { kind: "repos"; preview: RepoInspectPreview };

function extractError(err: unknown): string {
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  return String(err);
}

export function DiscoverView({ activeProject, locale }: DiscoverViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [subTab, setSubTab] = useState<DiscoverSubTab>("recommend");

  // Unified Recommendations state
  const [task, setTask] = useState("");
  const [categories, setCategories] = useState<Set<string>>(new Set(["skills", "mcp", "repos"]));
  const [profile, setProfile] = useState<DiscoveryProfile>("quick");
  const [result, setResult] = useState<OfflineDiscoveryResult | null>(null);
  const [selectedRec, setSelectedRec] = useState<DiscoveryRecommendation | null>(null);

  // MCP Inspector state
  const [mcpOverview, setMcpOverview] = useState<McpOverviewResult | null>(null);
  const [mcpServerId, setMcpServerId] = useState("");
  const [mcpAgent, setMcpAgent] = useState("antigravity");
  const [mcpInspectResult, setMcpInspectResult] = useState<McpInspectResult | null>(null);

  // Repositories state
  const [reposInput, setReposInput] = useState("");
  const [repoResult, setRepoResult] = useState<RepoInspectResult | null>(null);

  // Shared consent & loading state
  const [pendingConsent, setPendingConsent] = useState<PendingConsent | null>(null);
  const [skillDialogReq, setSkillDialogReq] = useState<SkillDialogRequest | null>(null);
  const [skillBannerMsg, setSkillBannerMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [onlineRunning, setOnlineRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const requestGenRef = useRef(0);

  const cancelConsentToken = useCallback((token: string | null | undefined) => {
    if (token) {
      void invoke("cancel_approval", { approvalToken: token }).catch(() => {});
    }
  }, []);

  const loadMcpOverview = useCallback(async () => {
    if (!activeProject?.exists) {
      setMcpOverview(null);
      return;
    }
    try {
      const data = await invoke<McpOverviewResult>("get_mcp_overview", {
        projectPath: activeProject.primary_path,
      });
      setMcpOverview(data);
    } catch {
      setMcpOverview(null);
    }
  }, [activeProject]);

  useEffect(() => {
    if (subTab === "mcp") {
      void loadMcpOverview();
    }
  }, [subTab, loadMcpOverview]);

  const handleAnalyzeOffline = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject?.exists || !task.trim()) return;
    const gen = ++requestGenRef.current;
    setLoading(true);
    setErrorMsg(null);
    setSelectedRec(null);
    try {
      const data = await invoke<OfflineDiscoveryResult>("run_offline_discovery", {
        projectPath: activeProject.primary_path,
        task: task.trim(),
        categories: Array.from(categories),
        profile,
      });
      if (requestGenRef.current === gen) {
        setResult(data);
      }
    } catch (err) {
      if (requestGenRef.current === gen) {
        setErrorMsg(extractError(err));
      }
    } finally {
      if (requestGenRef.current === gen) {
        setLoading(false);
      }
    }
  };

  const handlePreviewOnlineDiscovery = async () => {
    if (!activeProject?.exists || !task.trim()) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const catList = Array.from(categories);
      const preview = await invoke<OnlineDiscoveryPreview>("preview_online_discovery", {
        projectPath: activeProject.primary_path,
        task: task.trim(),
        categories: catList,
        profile,
      });
      setPendingConsent({
        kind: "discover",
        preview,
        task: task.trim(),
        categories: catList,
        profile,
      });
    } catch (err) {
      setErrorMsg(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  const handlePreviewMcpInspect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject?.exists || !mcpServerId.trim()) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const preview = await invoke<McpInspectPreview>("preview_mcp_inspect", {
        projectPath: activeProject.primary_path,
        identifier: mcpServerId.trim(),
        agent: mcpAgent,
      });
      setPendingConsent({ kind: "mcp", preview });
    } catch (err) {
      setErrorMsg(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  const handlePreviewRepoInspect = async (e: React.FormEvent) => {
    e.preventDefault();
    const ids = reposInput
      .split(/[,\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (ids.length === 0) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const preview = await invoke<RepoInspectPreview>("preview_repo_inspect", {
        identifiers: ids,
        compare: ids.length > 1,
      });
      setPendingConsent({ kind: "repos", preview });
    } catch (err) {
      setErrorMsg(extractError(err));
    } finally {
      setLoading(false);
    }
  };

  const handleCancelConsent = () => {
    if (!pendingConsent) return;
    if (pendingConsent.kind === "discover") {
      cancelConsentToken(pendingConsent.preview.consent_token);
    } else if (pendingConsent.kind === "mcp") {
      cancelConsentToken(pendingConsent.preview.consent_token);
    } else {
      cancelConsentToken(pendingConsent.preview.consent_token);
    }
    setPendingConsent(null);
  };

  const handleCancelInFlightOnline = () => {
    requestGenRef.current += 1;
    setOnlineRunning(false);
    setLoading(false);
    void invoke("cancel_online_operation").catch(() => {});
  };

  const handleApproveConsent = async () => {
    if (!pendingConsent) return;
    const current = pendingConsent;
    setPendingConsent(null);
    const gen = ++requestGenRef.current;
    setOnlineRunning(true);
    setLoading(true);
    setErrorMsg(null);
    try {
      if (current.kind === "discover") {
        if (!current.preview.consent_token) return;
        const data = await invoke<OfflineDiscoveryResult>("run_online_discovery", {
          consentToken: current.preview.consent_token,
          projectPath: current.preview.project_path,
          task: current.task,
          categories: current.categories,
          profile: current.profile,
          planDigest: current.preview.plan_digest,
        });
        if (requestGenRef.current === gen) {
          setResult(data);
          setSelectedRec(null);
        }
      } else if (current.kind === "mcp") {
        const data = await invoke<McpInspectResult>("run_mcp_inspect", {
          consentToken: current.preview.consent_token,
          projectPath: current.preview.project_path,
          identifier: current.preview.identifier,
          agent: current.preview.agent,
          planDigest: current.preview.plan_digest,
        });
        if (requestGenRef.current === gen) {
          setMcpInspectResult(data);
        }
      } else {
        const data = await invoke<RepoInspectResult>("run_repo_inspect", {
          consentToken: current.preview.consent_token,
          identifiers: current.preview.identifiers,
          compare: current.preview.compare,
          planDigest: current.preview.plan_digest,
        });
        if (requestGenRef.current === gen) {
          setRepoResult(data);
        }
      }
    } catch (err) {
      if (requestGenRef.current === gen) {
        setErrorMsg(extractError(err));
      }
    } finally {
      if (requestGenRef.current === gen) {
        setOnlineRunning(false);
        setLoading(false);
      }
    }
  };

  const consentModalData: OnlineConsentModalData | null = pendingConsent
    ? pendingConsent.kind === "discover"
      ? {
          onlineNeeded: pendingConsent.preview.online_needed,
          abstentionReason: pendingConsent.preview.abstention_reason,
          services: pendingConsent.preview.services,
          neverTransmitted: pendingConsent.preview.never_transmitted,
          budget: pendingConsent.preview.budget,
          expiresInSecs: pendingConsent.preview.consent_expires_in_secs,
        }
      : pendingConsent.kind === "mcp"
        ? {
            onlineNeeded: true,
            services: pendingConsent.preview.services,
            neverTransmitted: pendingConsent.preview.never_transmitted,
            expiresInSecs: pendingConsent.preview.consent_expires_in_secs,
          }
        : {
            onlineNeeded: true,
            services: pendingConsent.preview.services,
            neverTransmitted: pendingConsent.preview.never_transmitted,
            expiresInSecs: pendingConsent.preview.consent_expires_in_secs,
          }
    : null;

  const recommendations = result?.report.recommendations ?? [];
  const abstained =
    Boolean(result) &&
    recommendations.length === 0 &&
    Boolean(result?.report.decision && /sufficient|no external/i.test(result.report.decision));

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("discover.title")}</h1>
          <p className="text-[13px] mt-1" style={{ color: "var(--text-muted)" }}>
            {t("discover.subtitle")}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {activeProject?.exists && (
            <Button
              onPress={() => setSkillDialogReq({ kind: "quarantine" })}
              className="focus-ring px-3 py-1.5 rounded-lg text-xs font-medium border cursor-pointer interactive-row"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text)",
              }}
            >
              {t("discover.quarantinePinnedBtn")}
            </Button>
          )}
          <StatusBadge tone={result?.online ? "accent" : "ok"}>
            {result?.online ? (
              <Globe className="w-3 h-3" aria-hidden="true" />
            ) : (
              <GlobeLock className="w-3 h-3" aria-hidden="true" />
            )}
            {result?.online ? t("discover.onlineBadge") : t("discover.offlineBadge")}
          </StatusBadge>
        </div>
      </div>

      {skillBannerMsg && (
        <div
          role="status"
          className="rounded-lg border px-4 py-2.5 flex items-center justify-between gap-3 text-xs"
          style={{
            backgroundColor: "var(--ok-bg)",
            borderColor: "var(--ok-border)",
            color: "var(--ok-fg)",
          }}
        >
          <span>{skillBannerMsg}</span>
          <Button onPress={() => setSkillBannerMsg(null)} className="focus-ring underline cursor-pointer">
            OK
          </Button>
        </div>
      )}

      {/* Sub-navigation tabs */}
      <div
        role="group"
        aria-label="Discovery sections"
        className="inline-flex rounded-lg p-0.5 border"
        style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
      >
        {(
          [
            ["recommend", t("discover.tabRecommend"), Compass],
            ["mcp", t("discover.tabMcp"), Server],
            ["repos", t("discover.tabRepos"), FolderGit2],
          ] as const
        ).map(([id, label, Icon]) => {
          const active = subTab === id;
          return (
            <Button
              key={id}
              aria-pressed={active}
              onPress={() => {
                setSubTab(id);
                setErrorMsg(null);
              }}
              className="focus-ring inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer"
              style={{
                backgroundColor: active ? "var(--surface)" : "transparent",
                color: active ? "var(--text)" : "var(--text-muted)",
              }}
            >
              <Icon className="w-3.5 h-3.5" aria-hidden="true" />
              {label}
            </Button>
          );
        })}
      </div>

      {onlineRunning && (
        <div
          className="rounded-xl border px-4 py-3 flex items-center justify-between gap-3 text-xs"
          style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
        >
          <span>{t("agents.working")}</span>
          <Button
            onPress={handleCancelInFlightOnline}
            className="focus-ring inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-xs font-medium cursor-pointer"
            style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
          >
            <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
            {t("discover.cancelSearch")}
          </Button>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border px-4 py-3 text-xs flex items-start gap-2"
          style={{ backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-fg)" }}
        >
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* TAB 1: Unified Recommendations */}
      {subTab === "recommend" &&
        (!activeProject ? (
          <div className="card rounded-xl p-8 text-center text-xs" style={{ color: "var(--text-muted)" }}>
            {t("project.selectPrompt")}
          </div>
        ) : (
          <div className="space-y-5">
            <form onSubmit={handleAnalyzeOffline} className="card rounded-xl p-5 space-y-4">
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
                <Button
                  type="button"
                  isDisabled={loading || !task.trim()}
                  onPress={() => void handlePreviewOnlineDiscovery()}
                  className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-medium border cursor-pointer disabled:opacity-50"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  <Globe className="w-3.5 h-3.5" aria-hidden="true" />
                  {t("discover.searchOnline")}
                </Button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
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

                <div className="inline-flex items-center gap-1.5 text-xs">
                  {(["quick", "standard", "deep"] as const).map((p) => (
                    <Button
                      key={p}
                      onPress={() => setProfile(p)}
                      className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer"
                      style={{
                        backgroundColor: profile === p ? "var(--surface-subtle)" : "transparent",
                        borderColor: profile === p ? "var(--accent)" : "var(--border)",
                        color: profile === p ? "var(--text)" : "var(--text-muted)",
                      }}
                    >
                      {p === "quick"
                        ? t("discover.profileQuick")
                        : p === "standard"
                          ? t("discover.profileStandard")
                          : t("discover.profileDeep")}
                    </Button>
                  ))}
                </div>
              </div>
            </form>

            {result?.rate_limited && (
              <div
                className="rounded-lg border px-4 py-2.5 text-xs flex items-start gap-2"
                style={{
                  backgroundColor: "var(--warn-bg)",
                  borderColor: "var(--warn-border)",
                  color: "var(--warn-fg)",
                }}
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{t("discover.rateLimitBanner")}</span>
              </div>
            )}

            {result ? (
              <section className="card rounded-xl p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold inline-flex items-center gap-2">
                    <Compass className="w-4 h-4" style={{ color: "var(--accent)" }} aria-hidden="true" />
                    {t("discover.resultHeading")}
                  </h2>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {abstained && <StatusBadge tone="ok">{t("discover.abstentionBadge")}</StatusBadge>}
                    <StatusBadge tone="neutral">
                      {result.report.task_class ?? result.report.intent ?? "local analysis"} ·{" "}
                      {result.online ? "online=true" : "online=false"}
                    </StatusBadge>
                  </div>
                </div>

                {/* Stack, existing tools, and memory context chips */}
                <div className="flex flex-wrap gap-2 text-[11px]">
                  {(result.report.stack ?? []).map((tech) => (
                    <StatusBadge key={tech} tone="neutral">
                      {tech}
                    </StatusBadge>
                  ))}
                  {(result.report.existing ?? []).map((cap) => (
                    <StatusBadge key={cap} tone="ok">
                      {cap}
                    </StatusBadge>
                  ))}
                </div>

                {result.report.decision && (
                  <p className="text-xs font-medium" style={{ color: "var(--text)" }}>
                    {result.report.decision}
                    {result.report.next_action ? ` — ${result.report.next_action}` : ""}
                  </p>
                )}

                {recommendations.length > 0 && (
                  <div className="space-y-3">
                    {recommendations.map((rec) => {
                      const d = rec.details;
                      const isSkill = rec.category === "skills";
                      const isMcp = rec.category === "mcp";
                      const isRepo = rec.category === "repos";
                      return (
                        <article
                          key={`${rec.category}-${rec.name}`}
                          className="rounded-xl border p-4 space-y-2 text-xs"
                          style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-semibold text-[13px]">{rec.name}</span>
                                <StatusBadge tone="accent">{d?.classification ?? rec.category}</StatusBadge>
                                <StatusBadge tone="neutral">
                                  {d?.evidence_level === "verified"
                                    ? t("discover.evidenceVerified")
                                    : d?.evidence_level === "unknown"
                                      ? t("discover.evidenceUnknown")
                                      : t("discover.evidenceInferred")}
                                </StatusBadge>
                              </div>
                              <p className="mt-1" style={{ color: "var(--text-secondary)" }}>
                                {rec.why} · {rec.evidence}
                              </p>
                            </div>
                            <div className="flex items-center gap-1.5">
                              {isSkill && (
                                <Button
                                  onPress={() =>
                                    setSkillDialogReq({
                                      kind: "quarantine",
                                      repository: d?.source ?? "",
                                      commitSha: rec.revision ?? d?.revision ?? "",
                                      skillPath: d?.skill_path ?? "SKILL.md",
                                    })
                                  }
                                  className="focus-ring px-2.5 py-1 rounded-md text-[11px] font-medium cursor-pointer"
                                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                                >
                                  {t("discover.quarantineSkillAction")}
                                </Button>
                              )}
                              <Button
                                onPress={() => {
                                  if (isRepo) {
                                    setReposInput(rec.name);
                                    setSubTab("repos");
                                  } else if (isMcp) {
                                    setMcpServerId(rec.name);
                                    setSubTab("mcp");
                                  } else {
                                    setSelectedRec(selectedRec?.name === rec.name ? null : rec);
                                  }
                                }}
                                className="focus-ring px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer"
                                style={{
                                  backgroundColor: "var(--surface)",
                                  borderColor: "var(--border)",
                                  color: "var(--text)",
                                }}
                              >
                                {t("discover.inspectDetails")}
                              </Button>
                            </div>
                          </div>

                          {d && (
                            <dl className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 text-[11px]">
                              <div>
                                <dt style={{ color: "var(--text-muted)" }}>License</dt>
                                <dd className="font-medium">{d.license ?? t("discover.evidenceUnknown")}</dd>
                              </div>
                              <div>
                                <dt style={{ color: "var(--text-muted)" }}>Maintenance</dt>
                                <dd className="font-medium">{d.maintenance ?? t("discover.evidenceUnknown")}</dd>
                              </div>
                              <div>
                                <dt style={{ color: "var(--text-muted)" }}>Compatibility</dt>
                                <dd className="font-medium">{d.compatibility ?? t("discover.evidenceInferred")}</dd>
                              </div>
                            </dl>
                          )}

                          {rec.revision && (
                            <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                              Pinned revision: {rec.revision}
                            </div>
                          )}

                          {d?.security && (
                            <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                              {d.security}
                            </p>
                          )}
                          {isSkill && (
                            <p className="text-[11px]" style={{ color: "var(--warn-fg)" }}>
                              {t("discover.skillBoundaryNote")}
                            </p>
                          )}
                          {selectedRec?.name === rec.name && d?.limitations && (
                            <div
                              className="rounded-lg border p-2.5 text-[11px]"
                              style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                            >
                              <div>Overlap: {d.overlap ?? "None detected"}</div>
                              <div>Source: {d.source ?? rec.name}</div>
                              <div>Limitations: {d.limitations}</div>
                            </div>
                          )}
                        </article>
                      );
                    })}
                    <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                      {t("discover.starsDisclaimer")}
                    </p>
                  </div>
                )}

                <details className="rounded-lg border px-3.5 py-2.5 text-xs" style={{ borderColor: "var(--border)" }}>
                  <summary className="focus-ring cursor-pointer font-medium">
                    {t("discover.advancedOutput")}
                  </summary>
                  <pre
                    className="mt-2.5 p-3 rounded-lg border text-xs font-mono whitespace-pre-wrap leading-relaxed"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  >
                    {result.text}
                  </pre>
                </details>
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
          </div>
        ))}

      {/* TAB 2: Read-Only MCP Inspector */}
      {subTab === "mcp" &&
        (!activeProject ? (
          <div className="card rounded-xl p-8 text-center text-xs" style={{ color: "var(--text-muted)" }}>
            {t("project.selectPrompt")}
          </div>
        ) : (
          <div className="space-y-5">
            <section className="card rounded-xl p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">{t("discover.mcpOverviewTitle")}</h2>
                <StatusBadge tone="ok">{t("discover.offlineBadge")}</StatusBadge>
              </div>
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                {mcpOverview?.security_note ?? t("discover.mcpNoApplyNote")}
              </p>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
                {(mcpOverview?.agents ?? []).map((item) => (
                  <div
                    key={item.agent}
                    className="rounded-lg border p-3 space-y-1.5 text-xs"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">{friendlyAgentName(item.agent)}</span>
                      <StatusBadge tone={item.support === "declared" ? "accent" : "neutral"}>
                        {item.support}
                      </StatusBadge>
                    </div>
                    {item.project_path && (
                      <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                        Project: {item.project_path}
                      </div>
                    )}
                    {item.global_path && (
                      <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                        Global: {item.global_path}
                      </div>
                    )}
                    <div className="text-[11px]">
                      Configured servers:{" "}
                      <span className="font-mono">
                        {[...item.project_servers, ...item.global_servers].join(", ") || "none"}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <form onSubmit={handlePreviewMcpInspect} className="card rounded-xl p-5 space-y-3">
              <h2 className="text-sm font-semibold">{t("discover.mcpInspectTitle")}</h2>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  aria-label={t("discover.mcpPlaceholder")}
                  value={mcpServerId}
                  onChange={(e) => setMcpServerId(e.target.value)}
                  placeholder={t("discover.mcpPlaceholder")}
                  className="flex-1 min-w-[240px] px-3 py-2 rounded-lg border text-xs bg-transparent outline-none"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                />
                <select
                  aria-label="Assistant for MCP config diff"
                  value={mcpAgent}
                  onChange={(e) => setMcpAgent(e.target.value)}
                  className="px-2.5 py-2 rounded-lg border text-xs bg-transparent"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {["antigravity", "gemini", "codex", "claude", "grok", "codex-desktop"].map((a) => (
                    <option key={a} value={a}>
                      {friendlyAgentName(a)}
                    </option>
                  ))}
                </select>
                <Button
                  type="submit"
                  isDisabled={loading || !mcpServerId.trim()}
                  className="focus-ring px-3.5 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  {t("discover.mcpInspectBtn")}
                </Button>
              </div>
              <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                {t("discover.mcpNoApplyNote")}
              </p>

              {mcpInspectResult && (
                <div
                  className="rounded-lg border p-3.5 space-y-2 text-xs"
                  style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold">{mcpInspectResult.identifier}</span>
                    <StatusBadge tone={mcpInspectResult.found ? "ok" : "warn"}>
                      {mcpInspectResult.found ? t("discover.evidenceVerified") : "Not found"}
                    </StatusBadge>
                  </div>
                  {mcpInspectResult.errors.length > 0 && (
                    <p style={{ color: "var(--warn-fg)" }}>{mcpInspectResult.errors.join(" · ")}</p>
                  )}
                  <pre
                    className="p-2.5 rounded border text-[11px] font-mono whitespace-pre-wrap overflow-x-auto max-h-60"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}
                  >
                    {JSON.stringify(mcpInspectResult.diff, null, 2)}
                  </pre>
                </div>
              )}
            </form>
          </div>
        ))}

      {/* TAB 3: Public GitHub Repository Inspect & Compare */}
      {subTab === "repos" && (
        <div className="space-y-5">
          <form onSubmit={handlePreviewRepoInspect} className="card rounded-xl p-5 space-y-3">
            <h2 className="text-sm font-semibold">{t("discover.reposTitle")}</h2>
            <textarea
              aria-label={t("discover.reposPlaceholder")}
              rows={2}
              value={reposInput}
              onChange={(e) => setReposInput(e.target.value)}
              placeholder={t("discover.reposPlaceholder")}
              className="w-full px-3 py-2 rounded-lg border text-xs font-mono bg-transparent outline-none"
              style={{ borderColor: "var(--border)", color: "var(--text)" }}
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                {t("discover.reposNoCloneNote")}
              </p>
              <Button
                type="submit"
                isDisabled={loading || !reposInput.trim()}
                className="focus-ring px-3.5 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
              >
                {t("discover.reposInspectBtn")}
              </Button>
            </div>
          </form>

          {repoResult && (
            <section className="card rounded-xl p-5 space-y-3">
              {repoResult.rate_limited && (
                <div
                  className="rounded-lg border px-3 py-2 text-xs"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-fg)",
                  }}
                >
                  {t("discover.rateLimitBanner")}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(repoResult.report.repositories ?? []).map((row) => (
                  <article
                    key={row.repository}
                    className="rounded-lg border p-3.5 space-y-2 text-xs"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold">{row.repository}</span>
                      <StatusBadge tone="accent">{row.classification ?? row.status ?? "Reference"}</StatusBadge>
                    </div>
                    <dl className="grid grid-cols-2 gap-1.5 text-[11px]">
                      <div>
                        <dt style={{ color: "var(--text-muted)" }}>License</dt>
                        <dd className="font-medium">{row.license ?? t("discover.evidenceUnknown")}</dd>
                      </div>
                      <div>
                        <dt style={{ color: "var(--text-muted)" }}>Maintenance</dt>
                        <dd className="font-medium">{row.maintenance ?? t("discover.evidenceUnknown")}</dd>
                      </div>
                      <div>
                        <dt style={{ color: "var(--text-muted)" }}>Compatibility</dt>
                        <dd className="font-medium">{row.compatibility ?? t("discover.evidenceInferred")}</dd>
                      </div>
                      <div>
                        <dt style={{ color: "var(--text-muted)" }}>Integration</dt>
                        <dd className="font-medium">{row.integration_complexity ?? t("discover.evidenceUnknown")}</dd>
                      </div>
                    </dl>
                    {row.revision && (
                      <div className="text-[11px] font-mono" style={{ color: "var(--text-muted)" }}>
                        Commit: {row.revision.slice(0, 12)}
                      </div>
                    )}
                  </article>
                ))}
              </div>
              <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                {t("discover.starsDisclaimer")}
              </p>
            </section>
          )}
        </div>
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

      {consentModalData && (
        <Suspense fallback={null}>
          <OnlineConsentDialog
            data={consentModalData}
            busy={loading}
            locale={locale}
            onCancel={handleCancelConsent}
            onApprove={() => void handleApproveConsent()}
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
            onCompleted={async (msg) => {
              setSkillBannerMsg(msg);
            }}
          />
        </Suspense>
      )}
    </div>
  );
}
