import { AlertTriangle, CheckCircle2, FolderGit2, Folder, GitBranch, ShieldCheck, X } from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { StatusBadge } from "./StatusBadge";
import { localizePlannedCreate, translate, type TranslationKey } from "../i18n";
import type { Locale, ProjectEnrollmentPreview } from "../types";

interface EnrollmentDialogProps {
  preview: ProjectEnrollmentPreview | null;
  busy: boolean;
  applying: boolean;
  errorMessage: string | null;
  locale: Locale;
  onChangeShareWith: (projectId: string | null) => void;
  onRefreshPreview: () => void;
  onConfirm: () => void;
  onCancel: () => void;
}

export function EnrollmentDialog({
  preview,
  busy,
  applying,
  errorMessage,
  locale,
  onChangeShareWith,
  onRefreshPreview,
  onConfirm,
  onCancel,
}: EnrollmentDialogProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  if (!preview) return null;

  const isReconnect = preview.recommended_action === "reconnect";
  const isShare = preview.recommended_action === "share";
  const isBlocked = !preview.can_apply && !preview.requires_share_confirmation;

  const statusText = (() => {
    switch (preview.status) {
      case "already_enrolled":
        return t("projects.enrollStatusAlready");
      case "custom_home_bound":
        return t("projects.enrollStatusCustom");
      case "duplicate_origin":
        return t("projects.enrollStatusDuplicate");
      case "pointer_unregistered":
        return t("projects.enrollStatusAlias");
      case "custom_home_unavailable":
      case "pointer_orphaned":
      case "id_collision":
        return t("projects.enrollStatusBlocked");
      default:
        return t("projects.enrollStatusNew");
    }
  })();

  const confirmLabel = applying
    ? t("projects.enrollApplying")
    : isReconnect
      ? t("projects.enrollConfirmReconnect")
      : isShare
        ? t("projects.enrollConfirmShare")
        : t("projects.enrollConfirmAdd");

  return (
    <ModalOverlay
      isOpen={true}
      isDismissable={!applying}
      onOpenChange={(open) => {
        if (!open && !applying) onCancel();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(15, 23, 42, 0.55)" }}
    >
      <Modal
        className="w-full max-w-lg rounded-2xl border shadow-xl outline-none overflow-hidden"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
          color: "var(--text)",
        }}
      >
        <Dialog className="outline-none flex flex-col max-h-[85vh]">
          <div
            className="px-5 py-4 border-b flex items-start justify-between gap-3"
            style={{ borderColor: "var(--border)" }}
          >
            <div>
              <Heading slot="title" className="text-base font-semibold tracking-tight">
                {t("projects.enrollTitle")}
              </Heading>
              <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
                {t("projects.enrollSubtitle")}
              </p>
            </div>
            <Button
              aria-label={t("projects.enrollClose")}
              isDisabled={applying}
              onPress={onCancel}
              className="focus-ring p-1 rounded-md cursor-pointer interactive-row disabled:opacity-50"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>

          <div className="px-5 py-4 overflow-y-auto space-y-4 text-xs">
            {/* Folder Summary */}
            <div
              className="rounded-xl border p-3.5 space-y-2"
              style={{
                backgroundColor: "var(--surface-subtle)",
                borderColor: "var(--border)",
              }}
            >
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 min-w-0">
                  {preview.is_git_repo ? (
                    <FolderGit2 className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
                  ) : (
                    <Folder className="w-4 h-4 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
                  )}
                  <span className="text-[13px] font-semibold truncate">{preview.folder_name}</span>
                </div>
                <StatusBadge tone="neutral">
                  {preview.is_git_repo ? t("projects.enrollTypeGit") : t("projects.enrollTypeLocal")}
                </StatusBadge>
              </div>
              <p className="font-mono text-[11px] break-all" style={{ color: "var(--text-muted)" }}>
                {preview.project_path}
              </p>
              {preview.origin && (
                <p className="flex items-center gap-1.5 text-[11px]" style={{ color: "var(--text-muted)" }}>
                  <GitBranch className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate">{preview.origin}</span>
                </p>
              )}
              <div className="pt-1 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                <span className="font-medium">{t("projects.enrollMemoryLocation")}: </span>
                <span className="font-mono break-all">{preview.custom_home ?? preview.home}</span>
              </div>
            </div>

            {/* Status Callout */}
            <div
              role={isBlocked ? "alert" : "status"}
              className="rounded-xl border px-3.5 py-3 flex items-start gap-2.5"
              style={{
                backgroundColor: isBlocked ? "var(--err-bg)" : isReconnect ? "var(--ok-bg)" : "var(--surface-subtle)",
                borderColor: isBlocked ? "var(--err-border)" : isReconnect ? "var(--ok-border)" : "var(--border)",
                color: isBlocked ? "var(--err-fg)" : isReconnect ? "var(--ok-fg)" : "var(--text)",
              }}
            >
              {isBlocked ? (
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              )}
              <div className="space-y-1">
                <p className="font-medium">{statusText}</p>
                {preview.blocking_reason && <p className="opacity-90">{preview.blocking_reason}</p>}
              </div>
            </div>

            {/* Duplicate Git Repository Choices */}
            {preview.duplicates.length > 0 && !isReconnect && !isBlocked && (
              <fieldset className="space-y-2">
                <legend className="text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
                  {t("projects.enrollStatusDuplicate")}
                </legend>
                <div className="space-y-1.5">
                  <Button
                    isDisabled={busy || applying}
                    onPress={() => onChangeShareWith(null)}
                    aria-pressed={preview.share_with === null}
                    className="focus-ring w-full text-left rounded-lg border px-3 py-2 cursor-pointer interactive-row flex items-center justify-between gap-2"
                    style={{
                      borderColor: preview.share_with === null ? "var(--accent)" : "var(--border)",
                      backgroundColor: preview.share_with === null ? "var(--accent-soft)" : "var(--surface)",
                    }}
                  >
                    <span className="font-medium">{t("projects.enrollDuplicateSeparate")}</span>
                  </Button>
                  {preview.duplicates.map((dup) => {
                    const active = preview.share_with === dup.project_id;
                    return (
                      <Button
                        key={dup.project_id}
                        isDisabled={busy || applying}
                        onPress={() => onChangeShareWith(dup.project_id)}
                        aria-pressed={active}
                        className="focus-ring w-full text-left rounded-lg border px-3 py-2 cursor-pointer interactive-row space-y-0.5"
                        style={{
                          borderColor: active ? "var(--accent)" : "var(--border)",
                          backgroundColor: active ? "var(--accent-soft)" : "var(--surface)",
                        }}
                      >
                        <div className="font-medium">
                          {t("projects.enrollDuplicateShare")} {dup.name}
                        </div>
                        {dup.paths[0] && (
                          <div className="font-mono text-[11px] truncate" style={{ color: "var(--text-muted)" }}>
                            {dup.paths[0]}
                          </div>
                        )}
                      </Button>
                    );
                  })}
                </div>
              </fieldset>
            )}

            {/* Existing Pointer Alias Confirmation */}
            {preview.requires_share_confirmation && preview.existing_project_id && (
              <Button
                isDisabled={busy || applying}
                onPress={() => onChangeShareWith(preview.existing_project_id)}
                className="focus-ring w-full rounded-lg border px-3.5 py-2.5 font-medium cursor-pointer interactive-row text-left"
                style={{
                  borderColor: "var(--accent)",
                  backgroundColor: "var(--accent-soft)",
                  color: "var(--text)",
                }}
              >
                {t("projects.enrollConfirmAlias")}
              </Button>
            )}

            {/* Exact Files Created */}
            <div className="space-y-1.5">
              <h3 className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                {t("projects.enrollWhatChanges")}
              </h3>
              {preview.planned_creates.length === 0 ? (
                <p style={{ color: "var(--text-secondary)" }}>{t("projects.enrollNoChanges")}</p>
              ) : (
                <ul className="space-y-1 pl-4 list-disc" style={{ color: "var(--text-secondary)" }}>
                  {preview.planned_creates.map((item) => (
                    <li key={item} className="font-mono text-[11px] break-all">
                      {localizePlannedCreate(locale, item)}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Scope Guarantee */}
            <div
              className="rounded-lg border px-3 py-2 flex items-center gap-2 text-[11px]"
              style={{
                backgroundColor: "var(--surface-subtle)",
                borderColor: "var(--border)",
                color: "var(--text-secondary)",
              }}
            >
              <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
              <span>{t("projects.enrollSafetyNote")}</span>
            </div>

            {/* Inline Error (e.g. stale preview or expired confirmation) */}
            {errorMessage && (
              <div
                role="alert"
                className="rounded-lg border px-3.5 py-2.5 flex items-center justify-between gap-3"
                style={{
                  backgroundColor: "var(--err-bg)",
                  borderColor: "var(--err-border)",
                  color: "var(--err-fg)",
                }}
              >
                <span>{errorMessage}</span>
                <Button
                  isDisabled={busy || applying}
                  onPress={onRefreshPreview}
                  className="focus-ring shrink-0 px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  {t("projects.enrollRetryPreview")}
                </Button>
              </div>
            )}
          </div>

          <div
            className="px-5 py-3.5 border-t flex items-center justify-end gap-2.5"
            style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
          >
            <Button
              isDisabled={applying}
              onPress={onCancel}
              className="focus-ring px-3.5 py-2 rounded-lg border text-xs font-medium cursor-pointer interactive-row disabled:opacity-50"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text)",
              }}
            >
              {t("projects.enrollCancel")}
            </Button>
            <Button
              isDisabled={!preview.can_apply || !preview.approval_token || busy || applying}
              onPress={onConfirm}
              className="focus-ring px-4 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
              style={{
                backgroundColor: "var(--primary)",
                color: "var(--primary-fg)",
              }}
            >
              {busy ? t("projects.enrollRefreshing") : confirmLabel}
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
