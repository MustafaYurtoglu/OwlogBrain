import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { AlertTriangle, ShieldCheck, X } from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { StatusBadge } from "./StatusBadge";
import { localizeMemoryType, localizePlannedMemoryChange, translate, type TranslationKey } from "../i18n";
import type {
  Locale,
  MemoryNoteType,
  MemoryRecordItem,
  MemorySaveInput,
  MemorySavePreview,
  MemorySaveResult,
  ProjectSummary,
} from "../types";

interface MemoryDialogProps {
  isOpen: boolean;
  activeProject: ProjectSummary | null;
  editingRecord: MemoryRecordItem | null;
  locale: Locale;
  onClose: () => void;
  onSaved: (result: MemorySaveResult) => Promise<void>;
}

function splitCsv(raw: string): string[] {
  return raw
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function extractMessage(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  if (typeof err === "string" && err.trim()) return err;
  return fallback;
}

export function MemoryDialog({
  isOpen,
  activeProject,
  editingRecord,
  locale,
  onClose,
  onSaved,
}: MemoryDialogProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const canUseProject = Boolean(activeProject?.exists);

  const [scope, setScope] = useState<"project" | "global">("project");
  const [noteType, setNoteType] = useState<MemoryNoteType>("decision");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [tagsRaw, setTagsRaw] = useState("");
  const [filesRaw, setFilesRaw] = useState("");

  const [preview, setPreview] = useState<MemorySavePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setPreview(null);
    setErrorMsg(null);
    if (editingRecord) {
      setScope(editingRecord.scope === "global" ? "global" : "project");
      setNoteType(
        (["decision", "fact", "preference", "question", "checkpoint"].includes(editingRecord.type)
          ? editingRecord.type
          : "fact") as MemoryNoteType
      );
      setTitle(editingRecord.title);
      setBody(editingRecord.body);
      setTagsRaw(editingRecord.tags.join(", "));
      setFilesRaw(editingRecord.files.join(", "));
    } else {
      setScope(canUseProject ? "project" : "global");
      setNoteType("decision");
      setTitle("");
      setBody("");
      setTagsRaw("");
      setFilesRaw("");
    }
  }, [isOpen, editingRecord, canUseProject]);

  if (!isOpen) return null;

  const cancelPendingToken = () => {
    if (preview?.approval_token) {
      void invoke("cancel_approval", { approvalToken: preview.approval_token }).catch(() => {});
    }
  };

  const handleClose = () => {
    if (busy) return;
    cancelPendingToken();
    setPreview(null);
    onClose();
  };

  const buildInput = (): MemorySaveInput => ({
    scope,
    project_path: scope === "project" ? activeProject?.primary_path ?? null : null,
    type: noteType,
    title: title.trim(),
    body,
    tags: splitCsv(tagsRaw),
    files: scope === "project" ? splitCsv(filesRaw) : [],
    supersedes: editingRecord?.id ?? null,
  });

  const handlePreview = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    cancelPendingToken();
    try {
      const next = await invoke<MemorySavePreview>("preview_memory_save", {
        input: buildInput(),
      });
      setPreview(next);
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to validate this note."));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async () => {
    if (!preview) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const confirmInput: MemorySaveInput = {
        scope: preview.scope,
        project_path: preview.project_path,
        type: preview.type,
        title: preview.title,
        body: preview.body,
        tags: preview.tags,
        files: preview.files,
        supersedes: preview.supersedes,
      };
      const result = await invoke<MemorySaveResult>("confirm_memory_save", {
        approvalToken: preview.approval_token,
        input: confirmInput,
        projectId: preview.project_id,
        previewDigest: preview.preview_digest,
      });
      setPreview(null);
      await onSaved(result);
      onClose();
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to save note. Return to preview to try again."));
    } finally {
      setBusy(false);
    }
  };

  const heading = preview
    ? t("memory.dialogPreviewTitle")
    : editingRecord
      ? t("memory.dialogUpdateTitle")
      : t("memory.dialogNewTitle");

  const types: Array<[MemoryNoteType, TranslationKey]> = [
    ["decision", "memory.typeDecision"],
    ["fact", "memory.typeFact"],
    ["preference", "memory.typePreference"],
    ["question", "memory.typeQuestion"],
    ["checkpoint", "memory.typeCheckpoint"],
  ];

  return (
    <ModalOverlay
      isOpen={true}
      isDismissable={!busy}
      onOpenChange={(open) => {
        if (!open) handleClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(15, 23, 42, 0.55)" }}
    >
      <Modal
        className="w-full max-w-xl rounded-2xl border shadow-xl outline-none overflow-hidden"
        style={{
          backgroundColor: "var(--surface)",
          borderColor: "var(--border)",
          color: "var(--text)",
        }}
      >
        <Dialog className="outline-none flex flex-col max-h-[88vh]">
          <div
            className="px-5 py-4 border-b flex items-center justify-between gap-3"
            style={{ borderColor: "var(--border)" }}
          >
            <Heading slot="title" className="text-base font-semibold tracking-tight">
              {heading}
            </Heading>
            <Button
              aria-label={t("projects.enrollClose")}
              isDisabled={busy}
              onPress={handleClose}
              className="focus-ring p-1 rounded-md cursor-pointer interactive-row disabled:opacity-50"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </Button>
          </div>

          {!preview ? (
            <form onSubmit={handlePreview} className="flex flex-col flex-1 min-h-0">
              <div className="px-5 py-4 overflow-y-auto space-y-4 text-xs">
                {/* Scope selector (locked to original scope when updating/superseding) */}
                <div className="space-y-1.5">
                  <span className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                    {t("memory.scopeLabel")}
                  </span>
                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      isDisabled={!canUseProject || Boolean(editingRecord)}
                      onPress={() => setScope("project")}
                      aria-pressed={scope === "project"}
                      className="focus-ring px-3 py-2 rounded-lg border text-left font-medium cursor-pointer disabled:opacity-50"
                      style={{
                        borderColor: scope === "project" ? "var(--accent)" : "var(--border)",
                        backgroundColor: scope === "project" ? "var(--accent-soft)" : "var(--surface)",
                      }}
                    >
                      {t("memory.scopeProject")}
                      {activeProject ? ` · ${activeProject.name}` : ""}
                    </Button>
                    <Button
                      isDisabled={Boolean(editingRecord)}
                      onPress={() => setScope("global")}
                      aria-pressed={scope === "global"}
                      className="focus-ring px-3 py-2 rounded-lg border text-left font-medium cursor-pointer disabled:opacity-50"
                      style={{
                        borderColor: scope === "global" ? "var(--accent)" : "var(--border)",
                        backgroundColor: scope === "global" ? "var(--accent-soft)" : "var(--surface)",
                      }}
                    >
                      {t("memory.scopeGlobal")}
                    </Button>
                  </div>
                </div>

                {/* Category */}
                <div className="space-y-1.5">
                  <label htmlFor="mem-type" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                    {t("memory.typeLabel")}
                  </label>
                  <select
                    id="mem-type"
                    value={noteType}
                    onChange={(e) => setNoteType(e.target.value as MemoryNoteType)}
                    className="focus-ring w-full h-9 rounded-lg border px-3 text-xs"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  >
                    {types.map(([val, key]) => (
                      <option key={val} value={val}>
                        {t(key)}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Title */}
                <div className="space-y-1.5">
                  <label htmlFor="mem-title" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                    {t("memory.titleLabel")}
                  </label>
                  <input
                    id="mem-title"
                    type="text"
                    required
                    maxLength={200}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder={t("memory.titlePlaceholder")}
                    className="focus-ring w-full h-9 rounded-lg border px-3 text-xs"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  />
                </div>

                {/* Body */}
                <div className="space-y-1.5">
                  <label htmlFor="mem-body" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                    {t("memory.bodyLabel")}
                  </label>
                  <textarea
                    id="mem-body"
                    required
                    rows={5}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder={t("memory.bodyPlaceholder")}
                    className="focus-ring w-full rounded-lg border px-3 py-2 text-xs leading-relaxed resize-y"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  />
                </div>

                {/* Tags & Optional Project Files */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1.5">
                    <label htmlFor="mem-tags" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                      {t("memory.tagsLabel")}
                    </label>
                    <input
                      id="mem-tags"
                      type="text"
                      value={tagsRaw}
                      onChange={(e) => setTagsRaw(e.target.value)}
                      placeholder={t("memory.tagsPlaceholder")}
                      className="focus-ring w-full rounded-lg border px-3 py-2 text-xs"
                      style={{
                        backgroundColor: "var(--surface)",
                        borderColor: "var(--border)",
                        color: "var(--text)",
                      }}
                    />
                  </div>
                  {scope === "project" && (
                    <div className="space-y-1.5">
                      <label htmlFor="mem-files" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                        {t("memory.filesLabel")}
                      </label>
                      <input
                        id="mem-files"
                        type="text"
                        value={filesRaw}
                        onChange={(e) => setFilesRaw(e.target.value)}
                        placeholder={t("memory.filesPlaceholder")}
                        className="focus-ring w-full rounded-lg border px-3 py-2 text-xs font-mono"
                        style={{
                          backgroundColor: "var(--surface)",
                          borderColor: "var(--border)",
                          color: "var(--text)",
                        }}
                      />
                    </div>
                  )}
                </div>

                <div
                  className="rounded-lg border px-3 py-2 flex items-center gap-2 text-[11px]"
                  style={{
                    backgroundColor: "var(--surface-subtle)",
                    borderColor: "var(--border)",
                    color: "var(--text-muted)",
                  }}
                >
                  <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                  <span>{t("memory.secretHint")}</span>
                </div>

                {errorMsg && (
                  <div
                    role="alert"
                    className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2"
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
              </div>

              <div
                className="px-5 py-3.5 border-t flex items-center justify-end gap-2.5"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <Button
                  isDisabled={busy}
                  onPress={handleClose}
                  className="focus-ring px-3.5 py-2 rounded-lg border text-xs font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  {t("projects.enrollCancel")}
                </Button>
                <Button
                  type="submit"
                  isDisabled={busy || !title.trim() || !body.trim()}
                  className="focus-ring px-4 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
                >
                  {t("memory.previewBtn")}
                </Button>
              </div>
            </form>
          ) : (
            <div className="flex flex-col flex-1 min-h-0">
              <div className="px-5 py-4 overflow-y-auto space-y-4 text-xs">
                <div className="flex items-center gap-2 flex-wrap">
                  <StatusBadge tone="ok">{t("memory.confirmedBadge")}</StatusBadge>
                  <StatusBadge tone="neutral">
                    {preview.scope === "global" ? t("memory.scopeGlobal") : t("memory.scopeProject")}
                  </StatusBadge>
                  <StatusBadge tone="neutral">{localizeMemoryType(locale, preview.type)}</StatusBadge>
                </div>

                {preview.trust_transition === "explicit_user_confirmation" && (
                  <div
                    role="status"
                    className="rounded-lg border px-3.5 py-2.5"
                    style={{
                      backgroundColor: "var(--warn-bg)",
                      borderColor: "var(--warn-border)",
                      color: "var(--warn-fg)",
                    }}
                  >
                    {t("memory.observedConfirmNotice")}
                  </div>
                )}

                {preview.trust_transition === "supersede_confirmed" && (
                  <div
                    className="rounded-lg border px-3.5 py-2.5"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    {t("memory.supersedeNotice")}
                  </div>
                )}

                {preview.duplicate_record_id && (
                  <div
                    className="rounded-lg border px-3.5 py-2.5"
                    style={{
                      backgroundColor: "var(--surface-subtle)",
                      borderColor: "var(--border)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    {t("memory.duplicateNotice")}
                  </div>
                )}

                <div
                  className="rounded-xl border p-3.5 space-y-2"
                  style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
                >
                  <div className="text-[13px] font-semibold">{preview.title}</div>
                  <p className="whitespace-pre-wrap leading-relaxed" style={{ color: "var(--text-secondary)" }}>
                    {preview.body}
                  </p>
                  {preview.files.length > 0 && (
                    <div className="text-[11px] font-mono pt-1" style={{ color: "var(--text-muted)" }}>
                      {t("memory.filesHeading")}: {preview.files.join(", ")}
                    </div>
                  )}
                  {preview.tags.length > 0 && (
                    <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                      {preview.tags.map((tag) => `#${tag}`).join(" ")}
                    </div>
                  )}
                </div>

                <ul className="list-disc pl-4 space-y-1 text-[11px]" style={{ color: "var(--text-muted)" }}>
                  {preview.planned_changes.map((line) => (
                    <li key={line}>{localizePlannedMemoryChange(locale, line)}</li>
                  ))}
                </ul>

                {errorMsg && (
                  <div
                    role="alert"
                    className="rounded-lg border px-3.5 py-2.5"
                    style={{
                      backgroundColor: "var(--err-bg)",
                      borderColor: "var(--err-border)",
                      color: "var(--err-fg)",
                    }}
                  >
                    {errorMsg}
                  </div>
                )}
              </div>

              <div
                className="px-5 py-3.5 border-t flex items-center justify-between gap-2.5"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-subtle)" }}
              >
                <Button
                  isDisabled={busy}
                  onPress={() => {
                    cancelPendingToken();
                    setPreview(null);
                    setErrorMsg(null);
                  }}
                  className="focus-ring px-3 py-2 rounded-lg border text-xs font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                >
                  {t("memory.backToEdit")}
                </Button>
                <div className="flex items-center gap-2">
                  <Button
                    isDisabled={busy}
                    onPress={handleClose}
                    className="focus-ring px-3 py-2 rounded-lg border text-xs font-medium cursor-pointer"
                    style={{
                      backgroundColor: "var(--surface)",
                      borderColor: "var(--border)",
                      color: "var(--text)",
                    }}
                  >
                    {t("projects.enrollCancel")}
                  </Button>
                  <Button
                    isDisabled={busy}
                    onPress={() => void handleConfirm()}
                    className="focus-ring px-4 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                    style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
                  >
                    {busy ? t("memory.saving") : t("memory.confirmSave")}
                  </Button>
                </div>
              </div>
            </div>
          )}
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
