import {
  Component,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { invoke } from "@tauri-apps/api/core";
import { FolderGit2, RefreshCw } from "lucide-react";
import { Button } from "react-aria-components";
import { Sidebar } from "./components/Sidebar";
import { StatusBadge } from "./components/StatusBadge";
import { translate, type TranslationKey } from "./i18n";
import type {
  DesktopSnapshot,
  LaunchPreviewOptions,
  Locale,
  NavView,
  ProjectSummary,
  ProjectsListResult,
  ThemePreference,
  WorkerError,
} from "./types";
import { ProjectsView } from "./views/ProjectsView";

const AgentsView = lazy(() => import("./views/AgentsView").then((m) => ({ default: m.AgentsView })));
const CheckpointsView = lazy(() =>
  import("./views/CheckpointsView").then((m) => ({ default: m.CheckpointsView }))
);
const DiscoverView = lazy(() => import("./views/DiscoverView").then((m) => ({ default: m.DiscoverView })));
const MemoryView = lazy(() => import("./views/MemoryView").then((m) => ({ default: m.MemoryView })));
const SettingsView = lazy(() => import("./views/SettingsView").then((m) => ({ default: m.SettingsView })));

type EngineState = "loading" | "ready" | "error";

interface ViewBoundaryProps {
  resetKey: string;
  fallbackTitle: string;
  retryLabel: string;
  children: ReactNode;
}

interface ViewBoundaryState {
  failed: boolean;
}

class ViewErrorBoundary extends Component<ViewBoundaryProps, ViewBoundaryState> {
  state: ViewBoundaryState = { failed: false };

  static getDerivedStateFromError(): ViewBoundaryState {
    return { failed: true };
  }

  componentDidUpdate(prevProps: ViewBoundaryProps) {
    if (this.state.failed && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ failed: false });
    }
  }

  render() {
    if (this.state.failed) {
      return (
        <section
          role="alert"
          className="max-w-4xl mx-auto rounded-xl border p-5 flex items-center justify-between gap-4"
          style={{
            backgroundColor: "var(--err-bg)",
            borderColor: "var(--err-border)",
            color: "var(--err-fg)",
          }}
        >
          <p className="text-xs font-medium">{this.props.fallbackTitle}</p>
          <Button
            onPress={() => this.setState({ failed: false })}
            className="focus-ring shrink-0 px-3 py-1.5 text-xs font-medium rounded-lg border cursor-pointer"
            style={{
              backgroundColor: "var(--surface)",
              color: "var(--text)",
              borderColor: "var(--border)",
            }}
          >
            {this.props.retryLabel}
          </Button>
        </section>
      );
    }
    return this.props.children;
  }
}

const THEME_KEY = "owlogbrain.theme";
const LOCALE_KEY = "owlogbrain.locale";
const SIDEBAR_KEY = "owlogbrain.sidebar.collapsed";

function resolveTheme(pref: ThemePreference): "light" | "dark" {
  if (pref !== "system") return pref;
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

function normalizeError(err: unknown): WorkerError {
  if (typeof err === "object" && err !== null && "message" in err) {
    const candidate = err as Partial<WorkerError>;
    return {
      code: typeof candidate.code === "string" ? candidate.code : "ENGINE_ERROR",
      message: typeof candidate.message === "string" ? candidate.message : "Failed to contact local engine.",
      actionable_hint:
        typeof candidate.actionable_hint === "string"
          ? candidate.actionable_hint
          : "Try restarting the local engine.",
      diagnostics: Array.isArray(candidate.diagnostics) ? candidate.diagnostics : [],
    };
  }
  return {
    code: "TAURI_INVOKE_ERROR",
    message: typeof err === "string" ? err : "Unable to reach the OwlogBrain desktop backend.",
    actionable_hint: "Launch OwlogBrain via the native desktop app.",
    diagnostics: [],
  };
}

export function App() {
  const [activeView, setActiveView] = useState<NavView>("projects");
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [themePref, setThemePref] = useState<ThemePreference>(() => {
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      return saved === "light" || saved === "dark" || saved === "system" ? saved : "system";
    } catch {
      return "system";
    }
  });
  const [locale, setLocale] = useState<Locale>(() => {
    try {
      const saved = window.localStorage.getItem(LOCALE_KEY);
      return saved === "tr" ? "tr" : "en";
    } catch {
      return "en";
    }
  });

  const [engineState, setEngineState] = useState<EngineState>("loading");
  const [snapshot, setSnapshot] = useState<DesktopSnapshot | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [error, setError] = useState<WorkerError | null>(null);
  const [busy, setBusy] = useState(false);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const snapshotInFlightRef = useRef(false);

  const t = useCallback((k: TranslationKey) => translate(locale, k), [locale]);

  useEffect(() => {
    const applyTheme = () => {
      document.documentElement.dataset.theme = resolveTheme(themePref);
    };
    applyTheme();
    try {
      window.localStorage.setItem(THEME_KEY, themePref);
    } catch {
      // Ignore storage errors in restricted contexts
    }
    if (themePref !== "system") return;
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!media) return;
    const listener = () => applyTheme();
    media.addEventListener("change", listener);
    return () => media.removeEventListener("change", listener);
  }, [themePref]);

  useEffect(() => {
    document.documentElement.lang = locale;
    try {
      window.localStorage.setItem(LOCALE_KEY, locale);
    } catch {
      // Ignore
    }
  }, [locale]);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_KEY, sidebarCollapsed ? "1" : "0");
    } catch {
      // Ignore
    }
  }, [sidebarCollapsed]);

  const loadSnapshot = useCallback(async () => {
    if (snapshotInFlightRef.current) return;
    snapshotInFlightRef.current = true;
    setSnapshotLoading(true);
    try {
      const snap = await invoke<DesktopSnapshot>("get_desktop_snapshot");
      setSnapshot(snap);
    } catch {
      // Non-blocking: Diagnostics stays nullable if snapshot fails; user can retry via Refresh or Restart Engine.
    } finally {
      snapshotInFlightRef.current = false;
      setSnapshotLoading(false);
    }
  }, []);

  const loadCoreData = useCallback(async (restart = false, selectProjectId?: string) => {
    setBusy(true);
    setError(null);
    try {
      if (restart) {
        const snap = await invoke<DesktopSnapshot>("restart_engine");
        const projList = await invoke<ProjectsListResult>("list_projects");
        setSnapshot(snap);
        setProjects(projList.projects);
        setActiveProjectId((prev) => {
          if (selectProjectId && projList.projects.some((p) => p.project_id === selectProjectId)) {
            return selectProjectId;
          }
          return prev && projList.projects.some((p) => p.project_id === prev)
            ? prev
            : projList.projects[0]?.project_id ?? null;
        });
      } else {
        // Fetch only projects on the critical startup/refresh path so the UI becomes ready immediately.
        const projList = await invoke<ProjectsListResult>("list_projects");
        setProjects(projList.projects);
        setActiveProjectId((prev) => {
          if (selectProjectId && projList.projects.some((p) => p.project_id === selectProjectId)) {
            return selectProjectId;
          }
          return prev && projList.projects.some((p) => p.project_id === prev)
            ? prev
            : projList.projects[0]?.project_id ?? null;
        });
      }
      setEngineState("ready");
    } catch (err) {
      setError(normalizeError(err));
      setEngineState("error");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void invoke<LaunchPreviewOptions>("get_launch_preview_options")
      .then((opts) => {
        if (opts?.view) setActiveView(opts.view);
        if (opts?.theme) setThemePref(opts.theme);
        if (opts?.lang) setLocale(opts.lang);
      })
      .catch(() => {
        // Optional launch preview helper not available outside native Tauri shell
      });
    void loadCoreData(false);
  }, [loadCoreData]);

  // Lazily fetch engine diagnostics snapshot only when Settings needs it.
  useEffect(() => {
    if (engineState !== "ready" || snapshot !== null) return;
    if (activeView === "settings") {
      void loadSnapshot();
    }
  }, [activeView, engineState, snapshot, loadSnapshot]);

  // Keyboard navigation shortcuts: Cmd/Ctrl + 1..6 and Cmd/Ctrl + B
  useEffect(() => {
    const order: NavView[] = ["projects", "memory", "checkpoints", "agents", "discover", "settings"];
    const onKeyDown = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) return;
      if (e.key.toLowerCase() === "b") {
        e.preventDefault();
        setSidebarCollapsed((v) => !v);
        return;
      }
      const digit = Number(e.key);
      if (digit >= 1 && digit <= order.length) {
        e.preventDefault();
        setActiveView(order[digit - 1]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const activeProject = useMemo(
    () => projects.find((p) => p.project_id === activeProjectId) ?? null,
    [projects, activeProjectId]
  );

  const showProjectContext = activeView !== "projects" && activeView !== "settings";

  return (
    <div className="h-full flex overflow-hidden" style={{ backgroundColor: "var(--bg)", color: "var(--text)" }}>
      <Sidebar
        activeView={activeView}
        onSelectView={setActiveView}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        engineState={engineState}
        locale={locale}
      />

      <div className="flex-1 min-w-0 flex flex-col h-full">
        <header
          className="h-14 shrink-0 px-6 border-b flex items-center justify-between gap-4"
          style={{ backgroundColor: "var(--surface)", borderColor: "var(--border)" }}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            {showProjectContext ? (
              <Button
                onPress={() => setActiveView("projects")}
                className="focus-ring inline-flex items-center gap-2 px-2.5 py-1 rounded-md border text-xs cursor-pointer interactive-row max-w-xs"
                style={{
                  backgroundColor: "var(--surface-subtle)",
                  borderColor: "var(--border)",
                  color: "var(--text)",
                }}
              >
                <FolderGit2 className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--accent)" }} aria-hidden="true" />
                <span className="truncate font-medium">
                  {activeProject ? activeProject.name : t("project.noneSelected")}
                </span>
              </Button>
            ) : (
              <span className="text-xs font-medium" style={{ color: "var(--text-muted)" }}>
                {activeProject ? `${t("project.active")}: ${activeProject.name}` : "OwlogBrain"}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2.5">
            <StatusBadge tone="neutral">{t("engine.readonlyTag")}</StatusBadge>
            <Button
              aria-label={t("engine.refresh")}
              isDisabled={busy}
              onPress={() => {
                void loadCoreData(false);
                if (activeView === "settings") {
                  void loadSnapshot();
                }
              }}
              className="focus-ring p-1.5 rounded-md border cursor-pointer interactive-row disabled:opacity-50"
              style={{
                backgroundColor: "var(--surface)",
                borderColor: "var(--border)",
                color: "var(--text-secondary)",
              }}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
            </Button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto px-6 py-6">
          {engineState === "error" && error && (
            <section
              role="alert"
              className="max-w-4xl mx-auto mb-6 rounded-xl border p-5 space-y-2.5"
              style={{
                backgroundColor: "var(--err-bg)",
                borderColor: "var(--err-border)",
                color: "var(--err-fg)",
              }}
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="text-sm font-semibold">
                    {t("engine.error")} ({error.code})
                  </h2>
                  <p className="text-xs mt-1">{error.message}</p>
                  <p className="text-xs mt-1 opacity-90">{error.actionable_hint}</p>
                </div>
                <Button
                  isDisabled={busy}
                  onPress={() => void loadCoreData(true)}
                  className="focus-ring shrink-0 px-3 py-1.5 text-xs font-medium rounded-lg border cursor-pointer"
                  style={{
                    backgroundColor: "var(--surface)",
                    color: "var(--text)",
                    borderColor: "var(--border)",
                  }}
                >
                  {t("engine.retry")}
                </Button>
              </div>
            </section>
          )}

          {activeView === "projects" && (
            <ProjectsView
              projects={projects}
              activeProjectId={activeProjectId}
              onSelectProject={(project) => setActiveProjectId(project.project_id)}
              onProjectEnrolled={async (projectId) => {
                await loadCoreData(false, projectId);
              }}
              loading={engineState === "loading"}
              locale={locale}
            />
          )}

          {activeView !== "projects" && (
            <ViewErrorBoundary
              resetKey={activeView}
              fallbackTitle={t("engine.error")}
              retryLabel={t("engine.retry")}
            >
              <Suspense
                fallback={
                  <div
                    aria-busy="true"
                    className="max-w-4xl mx-auto card rounded-xl p-8 text-[13px]"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {t("engine.connecting")}
                  </div>
                }
              >
                {activeView === "memory" && (
                  <MemoryView
                    activeProject={activeProject}
                    locale={locale}
                    onDataChanged={() => loadCoreData(false)}
                  />
                )}

                {activeView === "checkpoints" && (
                  <CheckpointsView
                    activeProject={activeProject}
                    locale={locale}
                    onDataChanged={() => loadCoreData(false)}
                  />
                )}

                {activeView === "agents" && (
                  <AgentsView
                    activeProject={activeProject}
                    fallbackAgents={snapshot?.agents ?? []}
                    locale={locale}
                    onDataChanged={() => loadCoreData(false)}
                  />
                )}

                {activeView === "discover" && (
                  <DiscoverView activeProject={activeProject} locale={locale} />
                )}

                {activeView === "settings" && (
                  <SettingsView
                    themePref={themePref}
                    onChangeTheme={setThemePref}
                    locale={locale}
                    onChangeLocale={setLocale}
                    snapshot={snapshot}
                    snapshotLoading={snapshotLoading}
                    busy={busy}
                    onRestartEngine={() => void loadCoreData(true)}
                  />
                )}
              </Suspense>
            </ViewErrorBoundary>
          )}
        </main>
      </div>
    </div>
  );
}
