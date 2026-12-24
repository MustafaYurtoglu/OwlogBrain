import { Fragment, lazy, Suspense, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  AlertTriangle,
  Bot,
  Brain,
  Check,
  CheckCircle2,
  FolderGit2,
  FolderOpen,
  FolderPlus,
  GitBranch,
  History,
  X,
} from "lucide-react";
import { Button } from "react-aria-components";
import { BrandMark } from "../components/BrandMark";
import { StatusBadge } from "../components/StatusBadge";
import { translate, type TranslationKey } from "../i18n";
import type {
  Locale,
  ProjectEnrollmentPreview,
  ProjectEnrollmentResult,
  ProjectSummary,
} from "../types";

const EnrollmentDialog = lazy(() =>
  import("../components/EnrollmentDialog").then((m) => ({ default: m.EnrollmentDialog }))
);

function renderPathSegments(rawPath: string) {
  const parts = rawPath.split(/([\\/])/);
  return parts.map((part, idx) =>
    part === "\\" || part === "/" ? (
      <Fragment key={idx}>
        {part}
        <wbr />
      </Fragment>
    ) : (
      <Fragment key={idx}>{part}</Fragment>
    )
  );
}

interface ProjectsViewProps {
  projects: ProjectSummary[];
  activeProjectId: string | null;
  onSelectProject: (project: ProjectSummary) => void;
  onProjectEnrolled: (projectId: string) => Promise<void>;
  loading: boolean;
  locale: Locale;
}

function extractMessage(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  if (typeof err === "string" && err.trim()) return err;
  return fallback;
}

export function ProjectsView({
  projects,
  activeProjectId,
  onSelectProject,
  onProjectEnrolled,
  loading,
  locale,
}: ProjectsViewProps) {
  const t = (k: TranslationKey) => translate(locale, k);
  const [picking, setPicking] = useState(false);
  const [preview, setPreview] = useState<ProjectEnrollmentPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [applying, setApplying] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const activeTokenRef = useRef<string | null>(null);

  useEffect(() => {
    activeTokenRef.current = preview?.approval_token ?? null;
  }, [preview]);

  useEffect(() => {
    return () => {
      if (activeTokenRef.current) {
        void invoke("cancel_enrollment_preview", { approvalToken: activeTokenRef.current }).catch(() => {});
        activeTokenRef.current = null;
      }
    };
  }, []);

  const loadPreview = async (projectPath: string, shareWith: string | null) => {
    setPreviewBusy(true);
    setDialogError(null);
    try {
      // Cancel any superseded pending approval token before replacing preview.
      if (preview?.approval_token) {
        void invoke("cancel_enrollment_preview", { approvalToken: preview.approval_token }).catch(() => {});
      }
      const next = await invoke<ProjectEnrollmentPreview>("preview_project_enrollment", {
        projectPath,
        shareWith,
      });
      setPreview(next);
    } catch (err) {
      const msg = extractMessage(err, "Unable to inspect the selected folder.");
      if (preview) {
        setDialogError(msg);
      } else {
        setBanner({ tone: "err", text: msg });
      }
    } finally {
      setPreviewBusy(false);
    }
  };

  const handleAddProject = async () => {
    setPicking(true);
    setBanner(null);
    setDialogError(null);
    try {
      const selected = await invoke<string | null>("pick_project_folder", { locale });
      if (!selected) return; // Clean cancellation
      await loadPreview(selected, null);
    } catch (err) {
      setBanner({ tone: "err", text: extractMessage(err, "Unable to open folder picker.") });
    } finally {
      setPicking(false);
    }
  };

  const handleCancelDialog = () => {
    if (preview?.approval_token) {
      void invoke("cancel_enrollment_preview", { approvalToken: preview.approval_token }).catch(() => {});
    }
    setPreview(null);
    setDialogError(null);
  };

  const handleConfirmEnrollment = async () => {
    if (!preview || !preview.approval_token) return;
    setApplying(true);
    setDialogError(null);
    try {
      const result = await invoke<ProjectEnrollmentResult>("confirm_project_enrollment", {
        approvalToken: preview.approval_token,
        projectPath: preview.project_path,
        projectId: preview.project_id,
        shareWith: preview.share_with,
        previewDigest: preview.preview_digest,
      });
      setPreview(null);
      await onProjectEnrolled(result.project_id);
      const msg =
        result.status === "reconnected"
          ? t("projects.reconnectedSuccess")
          : result.shared
            ? t("projects.sharedSuccess")
            : t("projects.enrolledSuccess");
      setBanner({ tone: "ok", text: `${result.folder_name}: ${msg}` });
    } catch (err) {
      setDialogError(extractMessage(err, "Could not complete project setup. Please refresh the preview."));
    } finally {
      setApplying(false);
    }
  };

  const handleOpenFolder = async (projectPath: string) => {
    setBanner(null);
    try {
      await invoke("open_registered_project_folder", { projectPath });
    } catch (err) {
      setBanner({ tone: "err", text: extractMessage(err, "Unable to open this project folder.") });
    }
  };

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
          isDisabled={picking || previewBusy}
          onPress={() => void handleAddProject()}
          className="focus-ring inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-[13px] font-medium cursor-pointer disabled:opacity-60"
          style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
        >
          <FolderPlus className="w-4 h-4" aria-hidden="true" />
          {t("projects.add")}
        </Button>
      </div>

      {banner && (
        <div
          role={banner.tone === "err" ? "alert" : "status"}
          className="rounded-xl border px-4 py-3 flex items-center justify-between gap-3 text-xs"
          style={{
            backgroundColor: banner.tone === "ok" ? "var(--ok-bg)" : "var(--err-bg)",
            borderColor: banner.tone === "ok" ? "var(--ok-border)" : "var(--err-border)",
            color: banner.tone === "ok" ? "var(--ok-fg)" : "var(--err-fg)",
          }}
        >
          <div className="flex items-center gap-2 min-w-0">
            {banner.tone === "ok" ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
            ) : (
              <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            )}
            <span>{banner.text}</span>
          </div>
          <Button
            aria-label={t("projects.enrollCancel")}
            onPress={() => setBanner(null)}
            className="focus-ring p-1 rounded cursor-pointer"
          >
            <X className="w-3.5 h-3.5" aria-hidden="true" />
          </Button>
        </div>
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
          <div>
            <Button
              isDisabled={picking || previewBusy}
              onPress={() => void handleAddProject()}
              className="focus-ring inline-flex items-center gap-2 px-4 py-2 rounded-lg text-[13px] font-medium cursor-pointer disabled:opacity-60"
              style={{ backgroundColor: "var(--primary)", color: "var(--primary-fg)" }}
            >
              <FolderPlus className="w-4 h-4" aria-hidden="true" />
              {t("projects.add")}
            </Button>
          </div>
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
                : project.integration === "partial"
                  ? "accent"
                  : project.integration === "attention" || project.integration === "blocked" || project.integration === "unmanaged"
                    ? "warn"
                    : "neutral";
            const integrationLabel =
              project.integration === "applied"
                ? t("projects.assistantsConnected")
                : project.integration === "partial"
                  ? t("projects.assistantsPartial")
                  : project.integration === "attention" || project.integration === "blocked" || project.integration === "unmanaged"
                    ? t("projects.attention")
                    : t("projects.assistantsNotConnected");

            return (
              <li
                key={project.project_id}
                className="card rounded-xl p-4 space-y-3"
                style={{
                  borderColor: isSelected ? "var(--accent)" : "var(--border)",
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <Button
                    onPress={() => onSelectProject(project)}
                    aria-pressed={isSelected}
                    className="focus-ring flex items-center gap-3 min-w-0 flex-1 text-left cursor-pointer rounded-lg"
                  >
                    <div
                      className="w-9 h-9 rounded-lg flex items-center justify-center shrink-0"
                      style={{
                        backgroundColor: isSelected ? "var(--accent-soft)" : "var(--surface-subtle)",
                        color: isSelected ? "var(--accent)" : "var(--text-muted)",
                      }}
                    >
                      <FolderGit2 className="w-4 h-4" aria-hidden="true" />
                    </div>
                    <div className="min-w-0 flex items-center gap-2 flex-wrap">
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
                  </Button>

                  <div className="flex items-center gap-2 flex-wrap shrink-0">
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
                    <Button
                      isDisabled={!project.exists}
                      onPress={() => void handleOpenFolder(project.primary_path)}
                      className="focus-ring inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-medium cursor-pointer interactive-row disabled:opacity-40 disabled:cursor-not-allowed"
                      style={{
                        backgroundColor: "var(--surface)",
                        borderColor: "var(--border)",
                        color: "var(--text-secondary)",
                      }}
                    >
                      <FolderOpen className="w-3.5 h-3.5" aria-hidden="true" />
                      {t("projects.openFolder")}
                    </Button>
                  </div>
                </div>

                <div className="sm:pl-12 space-y-1 min-w-0">
                  <p
                    className="text-xs font-mono leading-relaxed break-words select-text"
                    style={{ color: "var(--text-muted)" }}
                    title={project.primary_path}
                  >
                    {renderPathSegments(project.primary_path)}
                  </p>
                  {!project.exists && (
                    <p className="text-[11px]" style={{ color: "var(--err-fg)" }}>
                      {t("projects.missingHint")}
                    </p>
                  )}
                  {project.origin && (
                    <p
                      className="text-[11px] flex items-center gap-1 truncate"
                      style={{ color: "var(--text-muted)" }}
                      title={project.origin}
                    >
                      <GitBranch className="w-3 h-3 shrink-0" aria-hidden="true" />
                      <span className="truncate">{project.origin}</span>
                    </p>
                  )}
                </div>

                <div
                  className="pt-3 border-t flex flex-wrap items-center justify-between gap-3 text-xs"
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
              </li>
            );
          })}
        </ul>
      )}

      {preview && (
        <Suspense fallback={null}>
          <EnrollmentDialog
            preview={preview}
            busy={previewBusy}
            applying={applying}
            errorMessage={dialogError}
            locale={locale}
            onChangeShareWith={(shareWith) => {
              if (preview) void loadPreview(preview.project_path, shareWith);
            }}
            onRefreshPreview={() => {
              if (preview) void loadPreview(preview.project_path, preview.share_with);
            }}
            onConfirm={() => void handleConfirmEnrollment()}
            onCancel={handleCancelDialog}
          />
        </Suspense>
      )}
    </div>
  );
}
