import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { AlertTriangle, GitBranch, ShieldCheck, X } from "lucide-react";
import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { localizeGitStatus, translate, type TranslationKey } from "../i18n";
import type {
  CheckpointSaveInput,
  CheckpointSavePreview,
  CheckpointSaveResult,
  Locale,
  ProjectSummary,
} from "../types";

interface CheckpointDialogProps {
  isOpen: boolean;
  activeProject: ProjectSummary | null;
  defaultPhase?: string;
  locale: Locale;
  onClose: () => void;
  onSaved: (result: CheckpointSaveResult) => Promise<void>;
}

function splitLines(raw: string): string[] {
  return raw
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

function splitFiles(raw: string): string[] {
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

export function CheckpointDialog({
  isOpen,
  activeProject,
  defaultPhase,
  locale,
  onClose,
  onSaved,
}: CheckpointDialogProps) {
  const t = (k: TranslationKey) => translate(locale, k);

  const [phase, setPhase] = useState("");
  const [task, setTask] = useState("");
  const [completedRaw, setCompletedRaw] = useState("");
  const [incompleteRaw, setIncompleteRaw] = useState("");
  const [nextAction, setNextAction] = useState("");
  const [blockersRaw, setBlockersRaw] = useState("");
  const [filesRaw, setFilesRaw] = useState("");
  const [testResultsRaw, setTestResultsRaw] = useState("");
  const [pendingRaw, setPendingRaw] = useState("");
  const [architectureRaw, setArchitectureRaw] = useState("");
  const [bugsRaw, setBugsRaw] = useState("");

  const [preview, setPreview] = useState<CheckpointSavePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setPreview(null);
    setErrorMsg(null);
    setPhase(defaultPhase ?? "");
    setTask("");
    setCompletedRaw("");
    setIncompleteRaw("");
    setNextAction("");
    setBlockersRaw("");
    setFilesRaw("");
    setTestResultsRaw("");
    setPendingRaw("");
    setArchitectureRaw("");
    setBugsRaw("");
  }, [isOpen, defaultPhase]);

  if (!isOpen || !activeProject?.exists) return null;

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

  const buildInput = (): CheckpointSaveInput => ({
    project_path: activeProject.primary_path,
    phase: phase.trim(),
    task: task.trim(),
    completed: splitLines(completedRaw),
    incomplete: splitLines(incompleteRaw),
    next_action: nextAction.trim(),
    blockers: splitLines(blockersRaw),
    files: splitFiles(filesRaw),
    test_results: splitLines(testResultsRaw),
    test_commands: [],
    pending: splitLines(pendingRaw),
    approved: [],
    architecture: splitLines(architectureRaw),
    bugs: splitLines(bugsRaw),
  });

  const handlePreview = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    cancelPendingToken();
    try {
      const next = await invoke<CheckpointSavePreview>("preview_checkpoint_save", {
        input: buildInput(),
      });
      setPreview(next);
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to preview this checkpoint."));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirm = async () => {
    if (!preview) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const confirmInput: CheckpointSaveInput = {
        project_path: preview.project_path,
        phase: preview.phase === "unknown" ? "" : preview.phase,
        task: preview.current_task,
        completed: preview.completed,
        incomplete: preview.incomplete,
        next_action: preview.next_action === "unknown" ? "" : preview.next_action,
        blockers: preview.blockers,
        files: preview.files,
        test_results: preview.test_results,
        test_commands: preview.test_commands,
        pending: preview.pending_decisions,
        approved: preview.approved_decisions,
        architecture: preview.architecture_decisions,
        bugs: preview.known_bugs,
      };
      const result = await invoke<CheckpointSaveResult>("confirm_checkpoint_save", {
        approvalToken: preview.approval_token,
        input: confirmInput,
        projectId: preview.project_id,
        previewDigest: preview.preview_digest,
      });
      setPreview(null);
      await onSaved(result);
      onClose();
    } catch (err) {
      setErrorMsg(extractMessage(err, "Unable to save checkpoint. Refresh the preview and try again."));
    } finally {
      setBusy(false);
    }
  };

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
              {preview ? t("checkpoints.dialogPreviewTitle") : t("checkpoints.dialogTitle")}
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
              <div className="px-5 py-4 overflow-y-auto space-y-3.5 text-xs">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label htmlFor="cp-phase" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                      {t("checkpoints.phase")}
                    </label>
                    <input
                      id="cp-phase"
                      type="text"
                      value={phase}
                      onChange={(e) => setPhase(e.target.value)}
                      placeholder={t("checkpoints.phasePlaceholder")}
                      className="focus-ring w-full rounded-lg border px-3 py-2 text-xs"
                      style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                    />
                  </div>
                  <div className="sm:col-span-2 space-y-1">
                    <label htmlFor="cp-task" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                      {t("checkpoints.task")} *
                    </label>
                    <input
                      id="cp-task"
                      type="text"
                      required
                      value={task}
                      onChange={(e) => setTask(e.target.value)}
                      placeholder={t("checkpoints.taskPlaceholder")}
                      className="focus-ring w-full rounded-lg border px-3 py-2 text-xs"
                      style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                    />
                  </div>
                </div>

                <div className="space-y-1">
                  <label htmlFor="cp-next" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                    {t("checkpoints.nextAction")}
                  </label>
                  <input
                    id="cp-next"
                    type="text"
                    value={nextAction}
                    onChange={(e) => setNextAction(e.target.value)}
                    placeholder={t("checkpoints.nextPlaceholder")}
                    className="focus-ring w-full rounded-lg border px-3 py-2 text-xs"
                    style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label htmlFor="cp-completed" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                      {t("checkpoints.completed")}
                    </label>
                    <textarea
                      id="cp-completed"
                      rows={3}
                      value={completedRaw}
                      onChange={(e) => setCompletedRaw(e.target.value)}
                      placeholder={t("checkpoints.completedPlaceholder")}
                      className="focus-ring w-full rounded-lg border px-3 py-2 text-xs resize-y"
                      style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                    />
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="cp-incomplete" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                      {t("checkpoints.incompleteLabel")}
                    </label>
                    <textarea
                      id="cp-incomplete"
                      rows={3}
                      value={incompleteRaw}
                      onChange={(e) => setIncompleteRaw(e.target.value)}
                      placeholder={t("checkpoints.incompletePlaceholder")}
                      className="focus-ring w-full rounded-lg border px-3 py-2 text-xs resize-y"
                      style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                    />
                  </div>
                </div>

                {/* Progressive disclosure for advanced fields */}
                <details
                  className="rounded-xl border px-3.5 py-2.5"
                  style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
                >
                  <summary className="focus-ring cursor-pointer font-medium rounded" style={{ color: "var(--text-secondary)" }}>
                    {t("checkpoints.moreDetails")}
                  </summary>
                  <div className="mt-3 space-y-3">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <label htmlFor="cp-blockers" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                          {t("checkpoints.blockersLabel")}
                        </label>
                        <textarea
                          id="cp-blockers"
                          rows={2}
                          value={blockersRaw}
                          onChange={(e) => setBlockersRaw(e.target.value)}
                          placeholder={t("checkpoints.blockersPlaceholder")}
                          className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs"
                          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                        />
                      </div>
                      <div className="space-y-1">
                        <label htmlFor="cp-files" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                          {t("checkpoints.filesLabel")}
                        </label>
                        <textarea
                          id="cp-files"
                          rows={2}
                          value={filesRaw}
                          onChange={(e) => setFilesRaw(e.target.value)}
                          placeholder={t("checkpoints.filesPlaceholder")}
                          className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs font-mono"
                          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label htmlFor="cp-tests" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                        {t("checkpoints.testResultsLabel")}
                      </label>
                      <textarea
                        id="cp-tests"
                        rows={2}
                        value={testResultsRaw}
                        onChange={(e) => setTestResultsRaw(e.target.value)}
                        placeholder={t("checkpoints.testResultsPlaceholder")}
                        className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs"
                        style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                      />
                      <p className="text-[11px]" style={{ color: "var(--text-muted)" }}>
                        {t("checkpoints.testNoExecNote")}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      <div className="space-y-1">
                        <label htmlFor="cp-pending" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                          {t("checkpoints.pending")}
                        </label>
                        <textarea
                          id="cp-pending"
                          rows={2}
                          value={pendingRaw}
                          onChange={(e) => setPendingRaw(e.target.value)}
                          placeholder={t("checkpoints.pendingPlaceholder")}
                          className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs"
                          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                        />
                      </div>
                      <div className="space-y-1">
                        <label htmlFor="cp-arch" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                          {t("checkpoints.architectureLabel")}
                        </label>
                        <textarea
                          id="cp-arch"
                          rows={2}
                          value={architectureRaw}
                          onChange={(e) => setArchitectureRaw(e.target.value)}
                          className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs"
                          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                        />
                      </div>
                      <div className="space-y-1">
                        <label htmlFor="cp-bugs" className="font-medium block" style={{ color: "var(--text-secondary)" }}>
                          {t("checkpoints.bugsLabel")}
                        </label>
                        <textarea
                          id="cp-bugs"
                          rows={2}
                          value={bugsRaw}
                          onChange={(e) => setBugsRaw(e.target.value)}
                          className="focus-ring w-full rounded-lg border px-2.5 py-1.5 text-xs"
                          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                        />
                      </div>
                    </div>
                  </div>
                </details>

                {errorMsg && (
                  <div
                    role="alert"
                    className="rounded-lg border px-3.5 py-2.5 flex items-start gap-2"
                    style={{ backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-fg)" }}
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
                  style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {t("projects.enrollCancel")}
                </Button>
                <Button
                  type="submit"
                  isDisabled={busy || !task.trim()}
                  className="focus-ring px-4 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                  style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
                >
                  {t("checkpoints.previewBtn")}
                </Button>
              </div>
            </form>
          ) : (
            <div className="flex flex-col flex-1 min-h-0">
              <div className="px-5 py-4 overflow-y-auto space-y-4 text-xs">
                <div
                  className="rounded-xl border p-3.5 space-y-2"
                  style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
                >
                  <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                    {t("checkpoints.semanticSummaryLabel")}
                  </div>
                  <div className="text-[13px] font-semibold">{preview.current_task}</div>
                  <div style={{ color: "var(--text-secondary)" }}>
                    <strong>{t("checkpoints.phase")}:</strong> {preview.phase}
                  </div>
                  <div style={{ color: "var(--text-secondary)" }}>
                    <strong>{t("checkpoints.nextAction")}:</strong> {preview.next_action}
                  </div>
                  {preview.completed.length > 0 && (
                    <div>
                      <strong>{t("checkpoints.completed")}:</strong> {preview.completed.join(" · ")}
                    </div>
                  )}
                  {preview.incomplete.length > 0 && (
                    <div>
                      <strong>{t("checkpoints.incompleteLabel")}:</strong> {preview.incomplete.join(" · ")}
                    </div>
                  )}
                  {preview.blockers.length > 0 && (
                    <div>
                      <strong>{t("checkpoints.blockersLabel")}:</strong> {preview.blockers.join(" · ")}
                    </div>
                  )}
                </div>

                <div
                  className="rounded-xl border p-3.5 space-y-1.5"
                  style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)" }}
                >
                  <div className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
                    {t("checkpoints.repoSnapshotLabel")}
                  </div>
                  <div className="font-mono inline-flex items-center gap-1.5" style={{ color: "var(--text-secondary)" }}>
                    <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>
                      {preview.git?.branch ?? "—"} · {preview.git?.commit ? preview.git.commit.slice(0, 7) : "—"} (
                      {localizeGitStatus(locale, preview.git?.status)})
                    </span>
                  </div>
                </div>

                <div
                  className="rounded-lg border px-3 py-2 flex items-center gap-2 text-[11px]"
                  style={{ backgroundColor: "var(--surface-subtle)", borderColor: "var(--border)", color: "var(--text-muted)" }}
                >
                  <ShieldCheck className="w-4 h-4 shrink-0" style={{ color: "var(--ok-fg)" }} aria-hidden="true" />
                  <span>{t("checkpoints.testNoExecNote")}</span>
                </div>

                {errorMsg && (
                  <div
                    role="alert"
                    className="rounded-lg border px-3.5 py-2.5"
                    style={{ backgroundColor: "var(--err-bg)", borderColor: "var(--err-border)", color: "var(--err-fg)" }}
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
                  style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                >
                  {t("memory.backToEdit")}
                </Button>
                <div className="flex items-center gap-2">
                  <Button
                    isDisabled={busy}
                    onPress={handleClose}
                    className="focus-ring px-3 py-2 rounded-lg border text-xs font-medium cursor-pointer"
                    style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)", color: "var(--text)" }}
                  >
                    {t("projects.enrollCancel")}
                  </Button>
                  <Button
                    isDisabled={busy}
                    onPress={() => void handleConfirm()}
                    className="focus-ring px-4 py-2 rounded-lg text-xs font-medium cursor-pointer disabled:opacity-50"
                    style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
                  >
                    {busy ? t("memory.saving") : t("checkpoints.confirmSave")}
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
