import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  Lock,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { StatusBadge } from "./StatusBadge";
import { friendlyAgentName, translate, type TranslationKey } from "../i18n";
import type {
  Locale,
  ProjectSummary,
  SkillInspectReport,
  SkillInstallResult,
  SkillManagePreview,
  SkillManageResult,
  SkillQuarantinePreview,
  SkillQuarantineResult,
} from "../types";

export type SkillDialogRequest =
  | {
      kind: "quarantine";
      repository?: string;
      commitSha?: string;
      skillPath?: string;
    }
  | {
      kind: "inspect";
      digest: string;
      defaultAgent?: string;
    }
  | {
      kind: "manage";
      destination: string;
      operation: "rollback" | "remove";
      agent?: string;
    };

interface SkillLifecycleDialogProps {
  request: SkillDialogRequest | null;
  activeProject: ProjectSummary | null;
  locale: Locale;
  onClose: () => void;
  onCompleted: (message: string) => Promise<void>;
}

const SKILL_AGENTS = ["antigravity", "codex", "claude", "grok", "gemini"] as const;

function extractErr(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  return fallback;
}

export function SkillLifecycleDialog({
  request,
  activeProject,
  locale,
  onClose,
  onCompleted,
}: SkillLifecycleDialogProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [mode, setMode] = useState<"quarantine" | "inspect" | "manage">("quarantine");

  // Quarantine form + online consent preview
  const [repo, setRepo] = useState("");
  const [commitSha, setCommitSha] = useState("");
  const [skillPath, setSkillPath] = useState("SKILL.md");
  const [qPreview, setQPreview] = useState<SkillQuarantinePreview | null>(null);
  const [downloading, setDownloading] = useState(false);

  // Inspect + explicit install approval
  const [inspectDigest, setInspectDigest] = useState("");
  const [targetAgent, setTargetAgent] = useState("antigravity");
  const [inspectReport, setInspectReport] = useState<SkillInspectReport | null>(null);

  // Rollback / Remove / Detach preview
  const [managePreview, setManagePreview] = useState<SkillManagePreview | null>(null);

  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const genRef = useRef(0);

  const cancelToken = useCallback((token: string | null | undefined) => {
    if (token) {
      void invoke("cancel_approval", { approvalToken: token }).catch(() => {});
    }
  }, []);

  const loadInspection = useCallback(
    async (digest: string, agent: string) => {
      if (!activeProject?.exists) return;
      setBusy(true);
      setErrorMsg(null);
      try {
        const rep = await invoke<SkillInspectReport>("inspect_quarantined_skill", {
          projectPath: activeProject.primary_path,
          digest,
          agent,
        });
        setInspectReport((prev) => {
          cancelToken(prev?.approval_token);
          return rep;
        });
      } catch (err) {
        setErrorMsg(extractErr(err, "Unable to inspect quarantined skill."));
      } finally {
        setBusy(false);
      }
    },
    [activeProject, cancelToken]
  );

  const loadManagePreview = useCallback(
    async (destination: string, operation: "rollback" | "remove", agent?: string) => {
      if (!activeProject?.exists) return;
      setBusy(true);
      setErrorMsg(null);
      try {
        const prev = await invoke<SkillManagePreview>("preview_skill_manage", {
          projectPath: activeProject.primary_path,
          destination,
          operation,
          agent: agent ?? null,
        });
        setManagePreview((old) => {
          cancelToken(old?.approval_token);
          return prev;
        });
      } catch (err) {
        setErrorMsg(extractErr(err, "Unable to preview skill operation."));
      } finally {
        setBusy(false);
      }
    },
    [activeProject, cancelToken]
  );

  useEffect(() => {
    if (!request || !activeProject?.exists) return;
    setErrorMsg(null);
    setQPreview(null);
    setInspectReport(null);
    setManagePreview(null);
    setDownloading(false);

    if (request.kind === "quarantine") {
      setMode("quarantine");
      setRepo(request.repository ?? "");
      setCommitSha(request.commitSha ?? "");
      setSkillPath(request.skillPath ?? "SKILL.md");
    } else if (request.kind === "inspect") {
      setMode("inspect");
      const agent = request.defaultAgent ?? "antigravity";
      setInspectDigest(request.digest);
      setTargetAgent(agent);
      void loadInspection(request.digest, agent);
    } else {
      setMode("manage");
      void loadManagePreview(request.destination, request.operation, request.agent);
    }
  }, [request, activeProject, loadInspection, loadManagePreview]);

  if (!request || !activeProject?.exists) return null;

  const handleClose = () => {
    if (busy && !downloading) return;
    if (downloading) {
      genRef.current += 1;
      void invoke("cancel_online_operation").catch(() => {});
      setDownloading(false);
    }
    cancelToken(qPreview?.consent_token);
    cancelToken(inspectReport?.approval_token);
    cancelToken(managePreview?.approval_token);
    setQPreview(null);
    setInspectReport(null);
    setManagePreview(null);
    onClose();
  };

  const handlePreviewQuarantine = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    cancelToken(qPreview?.consent_token);
    try {
      const next = await invoke<SkillQuarantinePreview>("preview_skill_quarantine", {
        projectPath: activeProject.primary_path,
        repository: repo.trim(),
        commitSha: commitSha.trim(),
        skillPath: skillPath.trim(),
      });
      setQPreview(next);
    } catch (err) {
      setErrorMsg(extractErr(err, "Unable to validate skill quarantine parameters."));
    } finally {
      setBusy(false);
    }
  };

  const handleRunQuarantine = async () => {
    if (!qPreview) return;
    const snap = qPreview;
    const gen = ++genRef.current;
    setBusy(true);
    setDownloading(true);
    setErrorMsg(null);
    try {
      const res = await invoke<SkillQuarantineResult>("run_skill_quarantine", {
        consentToken: snap.consent_token,
        projectPath: snap.project_path,
        projectId: snap.project_id,
        repository: snap.repository,
        commitSha: snap.commit_sha,
        skillPath: snap.skill_path,
        planDigest: snap.plan_digest,
      });
      if (genRef.current !== gen) return;
      setQPreview(null);
      setDownloading(false);
      setMode("inspect");
      setInspectDigest(res.digest);
      await loadInspection(res.digest, targetAgent);
    } catch (err) {
      if (genRef.current === gen) {
        setErrorMsg(extractErr(err, "Quarantine download failed."));
        setQPreview(null);
      }
    } finally {
      if (genRef.current === gen) {
        setDownloading(false);
        setBusy(false);
      }
    }
  };

  const handleCancelDownload = () => {
    genRef.current += 1;
    setDownloading(false);
    setBusy(false);
    void invoke("cancel_online_operation").catch(() => {});
  };

  const handleConfirmInstall = async () => {
    if (!inspectReport?.approval_token) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await invoke<SkillInstallResult>("confirm_skill_install", {
        approvalToken: inspectReport.approval_token,
        projectPath: inspectReport.project_path,
        projectId: inspectReport.project_id,
        digest: inspectReport.digest,
        agent: inspectReport.target_agent,
        destination: inspectReport.target_destination,
        previewDigest: inspectReport.approval_preview_digest,
      });
      setInspectReport(null);
      const msg =
        res.action === "shared"
          ? t("skills.successSharedAttached")
          : t("skills.successInstalled");
      await onCompleted(msg);
      onClose();
    } catch (err) {
      setErrorMsg(extractErr(err, "Unable to install skill."));
      setInspectReport((prev) => (prev ? { ...prev, approval_token: null } : null));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmManage = async () => {
    if (!managePreview?.approval_token) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await invoke<SkillManageResult>("confirm_skill_manage", {
        approvalToken: managePreview.approval_token,
        projectPath: managePreview.project_path,
        projectId: managePreview.project_id,
        destination: managePreview.destination,
        operation: managePreview.operation,
        agent: managePreview.agent || null,
        previewDigest: managePreview.preview_digest,
      });
      setManagePreview(null);
      const msg =
        res.action === "rolled-back"
          ? t("skills.successRolledBack")
          : res.action === "detached"
            ? t("skills.successDetached")
            : t("skills.successRemoved");
      await onCompleted(msg);
      onClose();
    } catch (err) {
      setErrorMsg(extractErr(err, "Unable to complete skill operation."));
      setManagePreview((prev) => (prev ? { ...prev, approval_token: null } : null));
    } finally {
      setBusy(false);
    }
  };

  const heading =
    mode === "quarantine"
      ? t("skills.dialogQuarantineTitle")
      : mode === "inspect"
        ? t("skills.dialogInspectTitle")
        : t("skills.dialogManageTitle");

  return (
    <ModalOverlay
      isOpen
      isDismissable={!busy || downloading}
      onOpenChange={(open) => {
        if (!open) handleClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(15, 23, 42, 0.55)" }}
    >
      <Modal className="w-full max-w-2xl rounded-2xl border shadow-xl card overflow-hidden">
        <Dialog className="outline-none flex flex-col max-h-[88vh]">
          <div
            className="px-6 py-4 border-b flex items-start justify-between gap-3 shrink-0"
            style={{ borderColor: "var(--border)" }}
          >
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
              <div>
                <Heading slot="title" className="text-base font-semibold tracking-tight">
                  {heading}
                </Heading>
                <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                  {activeProject.name}
                </p>
              </div>
            </div>
            <Button
              aria-label={t("agents.dialogClose")}
              onPress={handleClose}
              className="focus-ring p-1.5 rounded-lg cursor-pointer interactive-row"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>

          <div className="px-6 py-4 overflow-y-auto flex-1 min-h-0 space-y-4">

          {errorMsg && (
            <div
              role="alert"
              className="rounded-lg border px-3.5 py-2.5 text-xs flex items-start gap-2"
              style={{
                backgroundColor: "var(--err-bg)",
                borderColor: "var(--err-border)",
                color: "var(--err-fg)",
              }}
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* MODE 1: Quarantine Setup + Online Consent */}
          {mode === "quarantine" && !qPreview && (
            <form onSubmit={handlePreviewQuarantine} className="space-y-3 text-xs">
              <div className="space-y-1">
                <label htmlFor="skill-repo" className="block font-medium">
                  {t("skills.repoLabel")}
                </label>
                <input
                  id="skill-repo"
                  type="text"
                  required
                  value={repo}
                  onChange={(e) => setRepo(e.target.value)}
                  placeholder="owner/repository"
                  className="w-full px-3 py-2 rounded-lg border font-mono bg-transparent outline-none"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="skill-commit" className="block font-medium">
                  {t("skills.commitLabel")}
                </label>
                <input
                  id="skill-commit"
                  type="text"
                  required
                  value={commitSha}
                  onChange={(e) => setCommitSha(e.target.value)}
                  placeholder="40-character hexadecimal Git commit SHA"
                  className="w-full px-3 py-2 rounded-lg border font-mono bg-transparent outline-none"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="skill-path" className="block font-medium">
                  {t("skills.pathLabel")}
                </label>
                <input
                  id="skill-path"
                  type="text"
                  required
                  value={skillPath}
                  onChange={(e) => setSkillPath(e.target.value)}
                  placeholder="skills/example/SKILL.md"
                  className="w-full px-3 py-2 rounded-lg border font-mono bg-transparent outline-none"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                />
              </div>
              <div className="flex justify-end gap-2 pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                <Button
                  onPress={handleClose}
                  className="focus-ring px-3.5 py-1.5 rounded-lg border font-medium cursor-pointer"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {t("projects.enrollCancel")}
                </Button>
                <Button
                  type="submit"
                  isDisabled={busy || !repo.trim() || !commitSha.trim() || !skillPath.trim()}
                  className="focus-ring inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  <Download className="w-3.5 h-3.5" aria-hidden="true" />
                  {t("skills.previewDownloadBtn")}
                </Button>
              </div>
            </form>
          )}

          {mode === "quarantine" && qPreview && (
            <div className="space-y-3.5 text-xs">
              <div className="space-y-2">
                <h3 className="font-semibold">{t("discover.consentServicesHeading")}</h3>
                {qPreview.services.map((svc) => (
                  <div
                    key={svc.host}
                    className="rounded-lg border p-3 space-y-1"
                    style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                  >
                    <div className="font-mono font-semibold">{svc.host}</div>
                    <p style={{ color: "var(--text-secondary)" }}>{svc.purpose}</p>
                  </div>
                ))}
              </div>
              <div
                className="rounded-lg border p-3 space-y-1.5"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <div className="flex items-center gap-1.5 font-semibold">
                  <Lock className="w-3.5 h-3.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                  <span>{t("discover.consentNeverHeading")}</span>
                </div>
                <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  {qPreview.never_transmitted.map((item) => (
                    <li key={item}>• {item}</li>
                  ))}
                </ul>
                <div className="text-[11px] font-mono pt-1" style={{ color: "var(--text-muted)" }}>
                  Caps: ≤{qPreview.limits.max_files} files · ≤{Math.round(qPreview.limits.max_total_bytes / 1024)} KiB ·
                  depth ≤{qPreview.limits.max_depth} · ≤{qPreview.limits.max_seconds}s
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                {downloading ? (
                  <Button
                    onPress={handleCancelDownload}
                    className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border font-medium cursor-pointer"
                    style={{ borderColor: "var(--border)", color: "var(--text)" }}
                  >
                    <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
                    {t("discover.cancelSearch")}
                  </Button>
                ) : (
                  <>
                    <Button
                      onPress={() => {
                        cancelToken(qPreview.consent_token);
                        setQPreview(null);
                      }}
                      className="focus-ring px-3.5 py-1.5 rounded-lg border font-medium cursor-pointer"
                      style={{ borderColor: "var(--border)", color: "var(--text)" }}
                    >
                      {t("projects.enrollCancel")}
                    </Button>
                    <Button
                      isDisabled={busy}
                      onPress={() => void handleRunQuarantine()}
                      className="focus-ring px-4 py-1.5 rounded-lg font-medium cursor-pointer disabled:opacity-50"
                      style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                    >
                      {t("skills.approveDownloadBtn")}
                    </Button>
                  </>
                )}
              </div>
            </div>
          )}

          {/* MODE 2: Inspect Quarantined Skill & Explicit Approval */}
          {mode === "inspect" && inspectReport && (
            <div className="space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-semibold text-sm">{inspectReport.name}</div>
                  <div className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                    {inspectReport.repository}@{inspectReport.commit_sha.slice(0, 12)} · {inspectReport.skill_path}
                  </div>
                </div>
                <StatusBadge tone={inspectReport.install_allowed ? "ok" : "warn"}>
                  {inspectReport.install_allowed ? inspectReport.license_name : "Blocked"}
                </StatusBadge>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="skill-target-agent" className="block font-medium">
                  {t("skills.targetAgentLabel")}
                </label>
                <select
                  id="skill-target-agent"
                  value={targetAgent}
                  onChange={(e) => {
                    const nextAgent = e.target.value;
                    setTargetAgent(nextAgent);
                    void loadInspection(inspectDigest, nextAgent);
                  }}
                  className="w-full px-3 py-2 rounded-lg border bg-transparent"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {SKILL_AGENTS.map((a) => (
                    <option key={a} value={a}>
                      {friendlyAgentName(a)}
                    </option>
                  ))}
                </select>
                {inspectReport.adapter_note && (
                  <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                    {inspectReport.adapter_note}
                  </p>
                )}
              </div>

              {inspectReport.shared_impact.warning && (
                <div
                  className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" style={{ color: "var(--accent)" }} aria-hidden="true" />
                  <span>{inspectReport.shared_impact.warning}</span>
                </div>
              )}

              {inspectReport.blocking_reason && (
                <div
                  role="alert"
                  className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-fg)",
                  }}
                >
                  <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                  <span>{inspectReport.blocking_reason}</span>
                </div>
              )}

              {/* Clear 4-bucket security finding separation */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded-lg border p-3 space-y-1" style={{ borderColor: "var(--border)" }}>
                  <div className="font-semibold flex items-center gap-1.5" style={{ color: "var(--ok-fg)" }}>
                    <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t("skills.passedHeading")}</span>
                  </div>
                  <ul className="space-y-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                    {inspectReport.passed_checks.map((item) => (
                      <li key={item}>• {item}</li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-lg border p-3 space-y-1.5" style={{ borderColor: "var(--border)" }}>
                  {inspectReport.rejected_reasons.length > 0 && (
                    <div>
                      <div className="font-semibold" style={{ color: "var(--err-fg)" }}>
                        {t("skills.rejectedHeading")}
                      </div>
                      <ul className="space-y-0.5 text-[11px]" style={{ color: "var(--err-fg)" }}>
                        {inspectReport.rejected_reasons.map((item) => (
                          <li key={item}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {inspectReport.warnings.length > 0 && (
                    <div>
                      <div className="font-semibold" style={{ color: "var(--warn-fg)" }}>
                        {t("skills.warningsHeading")}
                      </div>
                      <ul className="space-y-0.5 text-[11px]" style={{ color: "var(--warn-fg)" }}>
                        {inspectReport.warnings.map((item) => (
                          <li key={item}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div>
                    <div className="font-semibold" style={{ color: "var(--text-muted)" }}>
                      {t("skills.unknownHeading")}
                    </div>
                    <ul className="space-y-0.5 text-[11px]" style={{ color: "var(--text-muted)" }}>
                      {inspectReport.unknown_items.map((item) => (
                        <li key={item}>• {item}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </div>

              <details className="rounded-lg border px-3.5 py-2.5" style={{ borderColor: "var(--border)" }}>
                <summary className="focus-ring cursor-pointer font-medium inline-flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                  {t("skills.inertPreviewHeading")} ({inspectReport.files.length})
                </summary>
                <div className="mt-2.5 space-y-2.5">
                  {inspectReport.files.map((file) => (
                    <div key={file.path} className="space-y-1">
                      <div className="flex justify-between font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                        <span>{file.path}</span>
                        <span>{file.bytes} B · {file.sha256.slice(0, 12)}</span>
                      </div>
                      <pre
                        className="p-2.5 rounded border text-[11px] font-mono whitespace-pre-wrap max-h-40 overflow-y-auto"
                        style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                      >
                        {file.excerpt}
                      </pre>
                    </div>
                  ))}
                </div>
              </details>

              <details className="rounded-lg border px-3.5 py-2.5" style={{ borderColor: "var(--border)" }}>
                <summary className="focus-ring cursor-pointer font-medium">
                  {t("skills.manifestDetailsHeading")}
                </summary>
                <dl className="mt-2 space-y-1 font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  <div>Destination: {inspectReport.target_destination}</div>
                  <div>Manifest SHA-256: {inspectReport.digest}</div>
                  <div>Tree SHA: {inspectReport.tree_sha}</div>
                  <div>License: {inspectReport.license_name} ({inspectReport.license_status})</div>
                </dl>
              </details>

              <div className="flex justify-end gap-2 pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                <Button
                  isDisabled={busy}
                  onPress={handleClose}
                  className="focus-ring px-3.5 py-1.5 rounded-lg border font-medium cursor-pointer"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {t("projects.enrollCancel")}
                </Button>
                <Button
                  isDisabled={busy || !inspectReport.can_approve_and_install || !inspectReport.approval_token}
                  onPress={() => void handleConfirmInstall()}
                  className="focus-ring px-4 py-1.5 rounded-lg font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  {busy ? t("agents.working") : t("skills.approveInstallBtn")}
                </Button>
              </div>
            </div>
          )}

          {/* MODE 3: Rollback / Remove / Detach Confirmation */}
          {mode === "manage" && managePreview && (
            <div className="space-y-4 text-xs">
              {managePreview.blocking_reason && (
                <div
                  role="alert"
                  className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-fg)",
                  }}
                >
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                  <span>{managePreview.blocking_reason}</span>
                </div>
              )}

              <div
                className="rounded-lg border p-3.5 space-y-1.5"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <div className="font-semibold">{managePreview.name}</div>
                <div className="font-mono text-[11px]" style={{ color: "var(--text-muted)" }}>
                  {managePreview.destination}
                </div>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {managePreview.owners.map((owner) => (
                    <StatusBadge key={owner} tone="accent">
                      {friendlyAgentName(owner)}
                    </StatusBadge>
                  ))}
                  <StatusBadge tone={managePreview.integrity_match ? "ok" : "warn"}>
                    {managePreview.integrity_match ? t("skills.verifiedOk") : t("skills.modifiedWarn")}
                  </StatusBadge>
                </div>
                {managePreview.planned_action === "detach_owner" && (
                  <p className="pt-1" style={{ color: "var(--text-secondary)" }}>
                    Detaches {friendlyAgentName(managePreview.agent)} only. Files remain intact for{" "}
                    {managePreview.remaining_owners.map(friendlyAgentName).join(", ")}.
                  </p>
                )}
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                <Button
                  isDisabled={busy}
                  onPress={handleClose}
                  className="focus-ring px-3.5 py-1.5 rounded-lg border font-medium cursor-pointer"
                  style={{ borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {t("projects.enrollCancel")}
                </Button>
                <Button
                  isDisabled={busy || !managePreview.can_apply || !managePreview.approval_token}
                  onPress={() => void handleConfirmManage()}
                  className="focus-ring px-4 py-1.5 rounded-lg font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--accent)", color: "var(--accent-fg)" }}
                >
                  {busy
                    ? t("agents.working")
                    : managePreview.operation === "rollback"
                      ? t("skills.confirmRollbackBtn")
                      : managePreview.planned_action === "detach_owner"
                        ? t("skills.confirmDetachBtn")
                        : t("skills.confirmRemoveBtn")}
                </Button>
              </div>
            </div>
          )}
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
