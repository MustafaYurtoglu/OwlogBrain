import { useCallback, useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { AlertTriangle, CheckCircle2, FileText, ShieldCheck, Webhook, X } from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { StatusBadge } from "./StatusBadge";
import { friendlyAgentName, localizeAgentBackendMessage, translate, type TranslationKey } from "../i18n";
import type {
  AgentIntegrationOperation,
  AgentIntegrationPreview,
  AgentIntegrationResult,
  HookChangePreview,
  HookChangeResult,
  HookManageOperation,
  Locale,
  ProjectSummary,
} from "../types";

export type AgentDialogRequest =
  | {
      kind: "integration";
      agent: string;
      operation: AgentIntegrationOperation;
    }
  | {
      kind: "hook";
      agent: string;
      operation: HookManageOperation;
    };

interface AgentActionDialogProps {
  request: AgentDialogRequest | null;
  activeProject: ProjectSummary | null;
  locale: Locale;
  onClose: () => void;
  onApplied: (message: string) => Promise<void>;
}

function extractMessage(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  if (typeof err === "string" && err.trim()) return err;
  return fallback;
}

function actionLabel(locale: Locale, action: string): string {
  const tr = locale === "tr";
  switch (action) {
    case "create":
      return tr ? "Dosya oluştur" : "Create file";
    case "append":
      return tr ? "Yönetilen bloğu sona ekle" : "Append managed block";
    case "replace":
      return tr ? "Yönetilen bloğu güncelle" : "Update managed block";
    case "unchanged":
      return tr ? "Zaten güncel" : "Already up to date";
    case "remove_region":
      return tr ? "Yönetilen bloğu kaldır (metniniz korunur)" : "Remove managed block (keep your text)";
    case "delete_file":
      return tr ? "Yalnızca Owlog dosyasını sil" : "Delete Owlog-only file";
    case "restore_backup":
      return tr ? "Önceki yedeği geri yükle" : "Restore previous backup";
    case "absent":
      return tr ? "Dosya mevcut değil" : "File not present";
    case "no_backup":
      return tr ? "Yedek bulunamadı" : "No backup available";
    case "kept":
      return tr ? "Korundu (uygulama sonrası düzenlenmiş)" : "Preserved (edited after apply)";
    case "refuse-unmarked":
      return tr ? "Mevcut özel dosya (ekleme onayı gerekli)" : "Existing custom file (opt-in required)";
    case "refuse-broken":
      return tr ? "Bozuk işaretçiler (engellendi)" : "Broken markers (blocked)";
    case "refuse-symlink":
      return tr ? "Sembolik bağlantı reddedildi" : "Symlink refused";
    case "create_hook_file":
      return tr ? "Proje içi otomatik devir dosyası oluştur" : "Create project-local handoff config";
    case "merge_existing":
      return tr ? "Mevcut proje dosyasıyla birleştir" : "Merge into existing project file";
    case "restore_previous_config":
      return tr ? "Önceki proje yapılandırmasını geri yükle" : "Restore previous project config";
    case "delete_hook_file":
      return tr ? "Owlog otomatik devir dosyasını kaldır" : "Remove Owlog handoff config";
    default:
      return action;
  }
}

export function AgentActionDialog({
  request,
  activeProject,
  locale,
  onClose,
  onApplied,
}: AgentActionDialogProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [merge, setMerge] = useState(false);
  const [ackShared, setAckShared] = useState(false);
  const [integrationPreview, setIntegrationPreview] = useState<AgentIntegrationPreview | null>(null);
  const [hookPreview, setHookPreview] = useState<HookChangePreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const cancelPendingToken = useCallback((token: string | null | undefined) => {
    if (token) {
      void invoke("cancel_approval", { approvalToken: token }).catch(() => {});
    }
  }, []);

  const loadPreview = useCallback(
    async (req: AgentDialogRequest, mergeFlag: boolean) => {
      if (!activeProject?.exists) return;
      setLoading(true);
      setErrorMsg(null);
      setAckShared(false);
      try {
        if (req.kind === "integration") {
          setHookPreview(null);
          const next = await invoke<AgentIntegrationPreview>("preview_agent_integration", {
            projectPath: activeProject.primary_path,
            agent: req.agent,
            operation: req.operation,
            merge: mergeFlag,
          });
          setIntegrationPreview((prev) => {
            cancelPendingToken(prev?.approval_token);
            return next;
          });
        } else {
          setIntegrationPreview(null);
          const next = await invoke<HookChangePreview>("preview_hook_change", {
            projectPath: activeProject.primary_path,
            agent: req.agent,
            operation: req.operation,
          });
          setHookPreview((prev) => {
            cancelPendingToken(prev?.approval_token);
            return next;
          });
        }
      } catch (err) {
        setErrorMsg(extractMessage(err, "Unable to build change preview."));
      } finally {
        setLoading(false);
      }
    },
    [activeProject, cancelPendingToken]
  );

  useEffect(() => {
    if (!request || !activeProject?.exists) return;
    setMerge(false);
    setAckShared(false);
    setIntegrationPreview(null);
    setHookPreview(null);
    void loadPreview(request, false);
  }, [request, activeProject, loadPreview]);

  if (!request || !activeProject?.exists) return null;

  const handleClose = () => {
    if (submitting) return;
    cancelPendingToken(integrationPreview?.approval_token);
    cancelPendingToken(hookPreview?.approval_token);
    setIntegrationPreview(null);
    setHookPreview(null);
    onClose();
  };

  const handleToggleMerge = (checked: boolean) => {
    setMerge(checked);
    void loadPreview(request, checked);
  };

  const handleConfirmIntegration = async () => {
    if (!integrationPreview?.approval_token) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await invoke<AgentIntegrationResult>("confirm_agent_integration", {
        approvalToken: integrationPreview.approval_token,
        projectPath: integrationPreview.project_path,
        projectId: integrationPreview.project_id,
        agent: integrationPreview.agent,
        operation: integrationPreview.operation,
        merge: integrationPreview.merge,
        acknowledgeSharedImpact: ackShared,
        previewDigest: integrationPreview.preview_digest,
      });
      setIntegrationPreview(null);
      const msg =
        !res.writes
          ? t("agents.alreadyUpToDate")
          : res.operation === "disconnect"
            ? t("agents.successDisconnected")
            : res.operation === "rollback"
              ? t("agents.successRolledBack")
              : t("agents.successConnected");
      await onApplied(msg);
      onClose();
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to apply assistant integration changes."));
      setIntegrationPreview((prev) => (prev ? { ...prev, approval_token: null } : null));
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmHook = async () => {
    if (!hookPreview?.approval_token) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await invoke<HookChangeResult>("confirm_hook_change", {
        approvalToken: hookPreview.approval_token,
        projectPath: hookPreview.project_path,
        projectId: hookPreview.project_id,
        agent: hookPreview.agent,
        operation: hookPreview.operation,
        previewDigest: hookPreview.preview_digest,
      });
      setHookPreview(null);
      const msg =
        res.operation === "enable"
          ? t("agents.successHookEnabled")
          : t("agents.successHookDisabled");
      await onApplied(msg);
      onClose();
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to update automatic handoff hooks."));
      setHookPreview((prev) => (prev ? { ...prev, approval_token: null } : null));
    } finally {
      setSubmitting(false);
    }
  };

  const hostLabel = friendlyAgentName(request.agent);
  const title =
    request.kind === "integration"
      ? request.operation === "disconnect"
        ? `${t("agents.disconnectAction")} · ${hostLabel}`
        : request.operation === "rollback"
          ? `${t("agents.rollbackAction")} · ${hostLabel}`
          : request.operation === "repair"
            ? `${t("agents.repairAction")} · ${hostLabel}`
            : `${t("agents.connectAction")} · ${hostLabel}`
      : request.operation === "enable"
        ? `${t("agents.enableHooksAction")} · ${hostLabel}`
        : `${t("agents.disableHooksAction")} · ${hostLabel}`;

  const confirmDisabled =
    loading ||
    submitting ||
    (request.kind === "integration"
      ? !integrationPreview?.can_apply ||
        !integrationPreview?.approval_token ||
        (integrationPreview.shared_impact.requires_shared_confirmation && !ackShared)
      : !hookPreview?.supported || !hookPreview?.can_apply || !hookPreview?.approval_token);

  const confirmLabel =
    request.kind === "integration"
      ? request.operation === "disconnect"
        ? t("agents.confirmDisconnect")
        : request.operation === "rollback"
          ? t("agents.confirmRollback")
          : t("agents.confirmApply")
      : request.operation === "enable"
        ? t("agents.confirmEnableHooks")
        : t("agents.confirmDisableHooks");

  return (
    <ModalOverlay
      isOpen
      isDismissable={!submitting}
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
              {request.kind === "hook" ? (
                <Webhook className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
              ) : (
                <FileText className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
              )}
              <div>
                <Heading slot="title" className="text-base font-semibold tracking-tight">
                  {title}
                </Heading>
                <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                  {activeProject.name}
                </p>
              </div>
            </div>
            <Button
              aria-label={t("agents.dialogClose")}
              isDisabled={submitting}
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

          {loading && (
            <p className="text-xs py-6 text-center" style={{ color: "var(--text-muted)" }}>
              {t("agents.working")}
            </p>
          )}

          {!loading && request.kind === "integration" && integrationPreview && (
            <div className="space-y-4">
              {integrationPreview.blocking_reason && (
                <div
                  className="rounded-lg border px-3.5 py-2.5 text-xs flex items-start gap-2"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-fg)",
                  }}
                >
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                  <span>{localizeAgentBackendMessage(locale, integrationPreview.blocking_reason)}</span>
                </div>
              )}

              {integrationPreview.needs_merge_opt_in && (
                <label
                  className="flex items-start gap-2.5 rounded-lg border p-3 text-xs cursor-pointer"
                  style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                >
                  <input
                    type="checkbox"
                    checked={merge}
                    onChange={(e) => handleToggleMerge(e.target.checked)}
                    className="mt-0.5 accent-amber-500"
                  />
                  <span>{t("agents.mergeOptInLabel")}</span>
                </label>
              )}

              {integrationPreview.shared_impact.is_shared && integrationPreview.shared_impact.warning && (
                <div
                  className="rounded-xl border p-3.5 space-y-2.5 text-xs"
                  style={{
                    backgroundColor: integrationPreview.shared_impact.requires_shared_confirmation
                      ? "var(--warn-bg)"
                      : "var(--surface-subtle)",
                    borderColor: integrationPreview.shared_impact.requires_shared_confirmation
                      ? "var(--warn-border)"
                      : "var(--border)",
                    color: integrationPreview.shared_impact.requires_shared_confirmation
                      ? "var(--warn-fg)"
                      : "var(--text)",
                  }}
                >
                  <div className="flex items-center gap-2 font-semibold">
                    <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
                    <span>{t("agents.sharedImpactTitle")}</span>
                  </div>
                  <p>{localizeAgentBackendMessage(locale, integrationPreview.shared_impact.warning)}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {integrationPreview.shared_impact.affected_hosts.map((host) => (
                      <StatusBadge key={host} tone={host === integrationPreview.agent ? "accent" : "warn"}>
                        {friendlyAgentName(host)}
                      </StatusBadge>
                    ))}
                  </div>
                  {integrationPreview.shared_impact.requires_shared_confirmation && (
                    <label className="flex items-start gap-2 pt-1 cursor-pointer font-medium">
                      <input
                        type="checkbox"
                        checked={ackShared}
                        onChange={(e) => setAckShared(e.target.checked)}
                        className="mt-0.5 accent-amber-500"
                      />
                      <span>{t("agents.sharedImpactConfirmLabel")}</span>
                    </label>
                  )}
                </div>
              )}

              <div className="space-y-2">
                <h3 className="text-xs font-semibold">{t("agents.affectedFiles")}</h3>
                <ul className="space-y-2">
                  {integrationPreview.files.map((file) => (
                    <li
                      key={file.filename}
                      className="rounded-lg border p-3 space-y-2 text-xs"
                      style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold">{file.filename}</span>
                          {file.shared_readers.length > 1 && (
                            <StatusBadge tone="neutral">{t("agents.sharedFileTag")}</StatusBadge>
                          )}
                        </div>
                        <StatusBadge
                          tone={
                            file.planned_action.startsWith("refuse-") || file.planned_action === "no_backup"
                              ? "warn"
                              : file.planned_action === "unchanged"
                                ? "neutral"
                                : "ok"
                          }
                        >
                          {actionLabel(locale, file.planned_action)}
                        </StatusBadge>
                      </div>

                      {file.has_user_content && (
                        <div className="space-y-1">
                          <div className="flex items-center gap-1.5 text-[11px]" style={{ color: "var(--ok-fg)" }}>
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                            <span>{t("agents.userContentPreserved")}</span>
                          </div>
                          {file.user_content_excerpt && (
                            <pre
                              className="text-[11px] font-mono whitespace-pre-wrap rounded border p-2 max-h-28 overflow-y-auto"
                              style={{
                                borderColor: "var(--border)",
                                backgroundColor: "var(--surface)",
                                color: "var(--text-secondary)",
                              }}
                            >
                              {file.user_content_excerpt}
                            </pre>
                          )}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </div>

              {integrationPreview.managed_region_preview && (
                <details
                  className="rounded-lg border px-3.5 py-2.5 text-xs"
                  style={{ borderColor: "var(--border)" }}
                >
                  <summary className="focus-ring cursor-pointer font-medium">
                    {t("agents.viewManagedRegion")} ({integrationPreview.managed_region_chars} {t("agents.charsUnit")})
                  </summary>
                  <pre
                    className="mt-2 text-[11px] font-mono whitespace-pre-wrap overflow-x-auto rounded p-2.5"
                    style={{ backgroundColor: "var(--surface-subtle)", color: "var(--text-secondary)" }}
                  >
                    {integrationPreview.managed_region_preview}
                  </pre>
                </details>
              )}

              <div
                className="rounded-lg border px-3 py-2 text-[11px] flex items-start gap-2"
                style={{
                  borderColor: "var(--border)",
                  backgroundColor: "var(--surface-subtle)",
                  color: "var(--text-muted)",
                }}
              >
                <ShieldCheck className="w-3.5 h-3.5 shrink-0 mt-0.5" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                <div className="space-y-0.5">
                  <p>{localizeAgentBackendMessage(locale, integrationPreview.enrollment_note)}</p>
                  {integrationPreview.live_verified_note && (
                    <p>{localizeAgentBackendMessage(locale, integrationPreview.live_verified_note)}</p>
                  )}
                </div>
              </div>
            </div>
          )}

          {!loading && request.kind === "hook" && hookPreview && (
            <div className="space-y-4">
              {hookPreview.blocking_reason && (
                <div
                  className="rounded-lg border px-3.5 py-2.5 text-xs flex items-start gap-2"
                  style={{
                    backgroundColor: "var(--warn-bg)",
                    borderColor: "var(--warn-border)",
                    color: "var(--warn-fg)",
                  }}
                >
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                  <span>{localizeAgentBackendMessage(locale, hookPreview.blocking_reason)}</span>
                </div>
              )}

              <div
                className="rounded-lg border p-3.5 space-y-2 text-xs"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-semibold">{hookPreview.hook_file ?? "Manual handoff"}</span>
                  <StatusBadge tone={hookPreview.can_apply ? "ok" : "warn"}>
                    {actionLabel(locale, hookPreview.planned_action)}
                  </StatusBadge>
                </div>
                {hookPreview.events.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {hookPreview.events.map((ev) => (
                      <StatusBadge key={ev} tone="neutral">
                        {ev}
                      </StatusBadge>
                    ))}
                  </div>
                )}
                <p style={{ color: "var(--text-secondary)" }}>
                  {localizeAgentBackendMessage(locale, hookPreview.global_config_note)}
                </p>
                {hookPreview.live_verified_note && (
                  <p style={{ color: "var(--text-muted)" }}>
                    {localizeAgentBackendMessage(locale, hookPreview.live_verified_note)}
                  </p>
                )}
              </div>

              {hookPreview.configuration_preview && (
                <details
                  className="rounded-lg border px-3.5 py-2.5 text-xs"
                  style={{ borderColor: "var(--border)" }}
                >
                  <summary className="focus-ring cursor-pointer font-medium">
                    {t("agents.viewHookConfig")}
                  </summary>
                  <pre
                    className="mt-2 text-[11px] font-mono whitespace-pre-wrap overflow-x-auto rounded p-2.5"
                    style={{ backgroundColor: "var(--surface-subtle)", color: "var(--text-secondary)" }}
                  >
                    {hookPreview.configuration_preview}
                  </pre>
                </details>
              )}
            </div>
          )}

          </div>

          <div
            className="px-6 py-3.5 border-t flex items-center justify-end gap-2 shrink-0"
            style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
          >
            <Button
              isDisabled={submitting}
              onPress={handleClose}
              className="focus-ring px-3.5 py-1.5 rounded-lg text-xs font-medium border cursor-pointer"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text)",
              }}
            >
              {t("projects.enrollCancel")}
            </Button>
            <Button
              isDisabled={confirmDisabled}
              onPress={() => {
                if (request.kind === "integration") {
                  void handleConfirmIntegration();
                } else {
                  void handleConfirmHook();
                }
              }}
              className="focus-ring px-4 py-1.5 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{
                backgroundColor: "var(--accent)",
                color: "var(--accent-fg)",
              }}
            >
              {submitting ? t("agents.working") : confirmLabel}
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
