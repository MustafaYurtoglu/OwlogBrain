import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const invokeMock = vi.fn();

vi.mock("@tauri-apps/api/core", () => ({
  invoke: (...args: unknown[]) => invokeMock(...args),
}));

const MOCK_SNAPSHOT = {
  engine_version: "0.1.0",
  protocol_version: "1.0",
  mode: "read-only",
  status: "ok",
  python_version: "3.13.18",
  sqlite_version: "3.55.0",
  fts5: true,
  fts5vocab: true,
  os_platform: "macos (darwin)",
  arch: "aarch64",
  runtime_source: "bundled-app-resources",
  transport: "stdio-content-length-jsonrpc-2.0",
  offline_only: true,
  listening_network_ports: false,
  telemetry: false,
  writes_enabled: false,
  allowlisted_methods: ["system.version", "projects.list", "memory.list"],
  memory_home_source: "default",
  memory_home_exists: true,
  agents_executed: false,
  agents_writes: false,
  agents: [
    {
      id: "codex",
      support: "supported",
      binary: "/opt/homebrew/bin/codex",
      app: null,
      bundle: null,
      version: null,
      reads: "AGENTS.md",
      hooks_support: "supported",
      skills_dir: ".agents/skills",
      mcp_support: "declared",
      detected: true,
      executed: false,
    },
    {
      id: "antigravity",
      support: "supported",
      binary: "/Users/example/.gemini/bin/agy",
      app: null,
      bundle: null,
      version: "1.6.3",
      reads: "AGENTS.md",
      hooks_support: "supported",
      skills_dir: ".agents/skills",
      mcp_support: "declared",
      detected: true,
      executed: false,
    },
    {
      id: "claude",
      support: "supported",
      binary: "/usr/local/bin/claude",
      app: null,
      bundle: null,
      version: null,
      reads: "CLAUDE.md",
      hooks_support: "supported",
      skills_dir: ".claude/skills",
      mcp_support: "declared",
      detected: true,
      executed: false,
    },
    {
      id: "gemini",
      support: "supported",
      binary: null,
      app: null,
      bundle: null,
      version: null,
      reads: "GEMINI.md",
      hooks_support: "manual",
      skills_dir: ".gemini/skills",
      mcp_support: "declared",
      detected: false,
      executed: false,
    },
    {
      id: "cursor",
      support: "unsupported",
      binary: null,
      app: null,
      bundle: null,
      version: null,
      reads: "none",
      hooks_support: "manual",
      skills_dir: null,
      mcp_support: "unsupported",
      detected: false,
      executed: false,
    },
  ],
};

const MOCK_PROJECTS = {
  home_source: "env",
  home_exists: true,
  writes: false,
  projects: [
    {
      project_id: "path-1111222233334444",
      name: "demo-workspace",
      primary_path: "/tmp/demo-workspace",
      paths: ["/tmp/demo-workspace"],
      origin: "https://github.com/example/demo-workspace",
      created: "2026-12-23T20:00:00Z",
      exists: true,
      confirmed_memories: 2,
      observed_memories: 1,
      checkpoint_status: "current",
      checkpoint_phase: "11.4",
      checkpoint_task: "Verify accessible minimalist views",
      checkpoint_updated: "2026-12-23T20:10:00Z",
      agents_md: "ok",
      claude_md: "not rendered",
      gemini_md: "not rendered",
      integration: "applied",
    },
  ],
};

const MOCK_MEMORIES = {
  project_id: "path-1111222233334444",
  writes: false,
  counts: { confirmed: 1, observed: 1, global: 0, superseded: 1 },
  superseded_records: [
    {
      id: "20261222T190000Z-000000",
      type: "decision",
      scope: "project",
      title: "Earlier storage draft",
      created: "2026-12-22T19:00:00Z",
      updated: "2026-12-23T20:00:00Z",
      valid_to: "2026-12-23T20:00:00Z",
      source: "user",
      trust: "confirmed",
      tags: ["storage"],
      files: [],
      supersedes: [],
      body: "Initial draft before FTS5 index note.",
      untrusted: true,
    },
  ],
  records: [
    {
      id: "20261223T200000Z-aaaaaa",
      type: "decision",
      scope: "project",
      title: "Canonical Markdown storage",
      created: "2026-12-23T20:00:00Z",
      updated: "2026-12-23T20:00:00Z",
      source: "user",
      trust: "confirmed",
      tags: ["storage"],
      files: ["owlog/store.py"],
      supersedes: ["20261222T190000Z-000000"],
      valid_to: null,
      body: "Markdown files are canonical; SQLite FTS5 is rebuildable.",
      untrusted: true,
    },
    {
      id: "20261223T200500Z-bbbbbb",
      type: "fact",
      scope: "project",
      title: "Agent observed note",
      created: "2026-12-23T20:05:00Z",
      updated: "2026-12-23T20:05:00Z",
      source: "agent",
      trust: "observed",
      tags: [],
      files: [],
      supersedes: [],
      valid_to: null,
      body: "Observed detail kept separate from confirmed records.",
      untrusted: true,
    },
  ],
};

const MOCK_CHECKPOINTS = {
  project_path: "/tmp/demo-workspace",
  writes: false,
  history: {
    current: "20261223T201000Z-cccccc",
    checkpoints: [
      {
        checkpoint_id: "20261223T201000Z-cccccc",
        created_at: "2026-12-23T20:10:00Z",
        phase: "11.4",
        current_task: "Verify accessible minimalist views",
        current: true,
      },
    ],
  },
  latest: {
    status: "current",
    checkpoint_id: "20261223T201000Z-cccccc",
    phase: "11.4",
    current_task: "Verify accessible minimalist views",
    next_action: "Run visual screenshot checks",
    completed: ["Built collapsible sidebar"],
    git: { branch: "main", commit: "bc38aea14a", status: "clean" },
  },
  resume: {},
  resume_text: "status: current\nphase: 11.4\n",
};

const MOCK_AGENTS = {
  project_path: "/tmp/demo-workspace",
  project_id: "path-1111222233334444",
  integration: "applied",
  agents_md: "651",
  claude_md: "not rendered",
  gemini_md: "not rendered",
  hooks: "not installed",
  launcher_state: "ok",
  executed: false,
  writes: false,
  agents: MOCK_SNAPSHOT.agents,
};

const MOCK_DISCOVER = {
  project_path: "/tmp/demo-workspace",
  online: false,
  writes: false,
  report: { intent: "feature planning" },
  text: "Task: feature planning (offline)\nStack: python\nLocal plan only.\n",
};

function installDefaultInvokeMock() {
  invokeMock.mockImplementation((cmd: string) => {
    switch (cmd) {
      case "get_launch_preview_options":
        return Promise.resolve({ view: null, theme: null, lang: null });
      case "get_desktop_snapshot":
      case "restart_engine":
        return Promise.resolve(MOCK_SNAPSHOT);
      case "list_projects":
        return Promise.resolve(MOCK_PROJECTS);
      case "list_memories":
        return Promise.resolve(MOCK_MEMORIES);
      case "get_checkpoints":
        return Promise.resolve(MOCK_CHECKPOINTS);
      case "get_project_agents":
        return Promise.resolve(MOCK_AGENTS);
      case "run_offline_discovery":
        return Promise.resolve(MOCK_DISCOVER);
      default:
        return Promise.reject(new Error(`Unexpected command: ${cmd}`));
    }
  });
}

async function assertNoAxeViolations(container: HTMLElement) {
  const results = await axe.run(container, {
    rules: {
      // jsdom does not compute CSS background contrast; color tokens are verified manually & visually.
      "color-contrast": { enabled: false },
    },
  });
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious).toEqual([]);
}

describe("OwlogBrain Phase 11.4 Desktop UI", () => {
  beforeEach(() => {
    window.localStorage.clear();
    installDefaultInvokeMock();
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders all 6 views with real backend data and passes axe accessibility checks", async () => {
    const { container } = render(<App />);

    // 1. Projects (default) — renders promptly from list_projects without blocking on snapshot
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());
    expect(invokeMock).not.toHaveBeenCalledWith("get_desktop_snapshot");
    await assertNoAxeViolations(container);

    // 2. Memory (with confirmed & observed provenance separation)
    fireEvent.click(screen.getByRole("button", { name: "Memory" }));
    await waitFor(() => expect(screen.getAllByText("Canonical Markdown storage").length).toBeGreaterThan(0));
    expect(screen.getAllByText("Confirmed").length).toBeGreaterThan(0);
    expect(screen.getByText("Agent observed")).toBeInTheDocument();
    await assertNoAxeViolations(container);

    // 3. Checkpoints
    fireEvent.click(screen.getByRole("button", { name: "Checkpoints" }));
    await waitFor(() => expect(screen.getAllByText("Verify accessible minimalist views").length).toBeGreaterThan(0));
    await assertNoAxeViolations(container);

    // 4. Agents — verifies installed vs connected separation (Codex & Antigravity connected via AGENTS.md, Claude not connected, Gemini supported/not installed)
    fireEvent.click(screen.getByRole("button", { name: "Agents" }));
    await waitFor(() => expect(screen.getByText("v1.6.3")).toBeInTheDocument());
    expect(screen.getByText("Codex CLI")).toBeInTheDocument();
    expect(screen.getByText("Google Antigravity")).toBeInTheDocument();
    expect(screen.getAllByText("Connected to project").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("Not connected").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Automatic handoff available").length).toBeGreaterThan(0);
    expect(screen.getByText("Gemini CLI")).toBeInTheDocument();
    expect(screen.getAllByText("Manual handoff").length).toBeGreaterThan(0);
    await assertNoAxeViolations(container);

    // 5. Discover — runs offline analysis without network
    fireEvent.click(screen.getByRole("button", { name: "Discover" }));
    const input = await screen.findByPlaceholderText("Describe what you are building or investigating…");
    fireEvent.change(input, { target: { value: "Plan read-only view" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze Offline" }));
    await waitFor(() => expect(screen.getByText(/Local plan only/)).toBeInTheDocument());
    await assertNoAxeViolations(container);

    // 6. Settings — lazily loads diagnostics snapshot and switches Light/Dark theme + English/Turkish live
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => expect(screen.getByText("Appearance")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText("3.13.18")).toBeInTheDocument());
    expect(invokeMock).toHaveBeenCalledWith("get_desktop_snapshot");

    fireEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");

    fireEvent.click(screen.getByRole("radio", { name: "Light" }));
    expect(document.documentElement.dataset.theme).toBe("light");

    fireEvent.click(screen.getByRole("radio", { name: "Türkçe" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Ayarlar" })).toBeInTheDocument());
    expect(document.documentElement.lang).toBe("tr");
    await assertNoAxeViolations(container);
  });

  it("shows welcoming empty state when no projects are registered", async () => {
    invokeMock.mockImplementation((cmd: string) => {
      if (cmd === "list_projects") {
        return Promise.resolve({ home_source: "default", home_exists: false, projects: [], writes: false });
      }
      if (cmd === "get_desktop_snapshot") return Promise.resolve(MOCK_SNAPSHOT);
      if (cmd === "get_launch_preview_options") return Promise.resolve({ view: null, theme: null, lang: null });
      return Promise.resolve({});
    });

    render(<App />);
    await waitFor(() => expect(screen.getByText("Welcome to OwlogBrain")).toBeInTheDocument());
  });

  it("completes two-phase project enrollment with accessible dialog, cancel cleanup, and open folder", async () => {
    const enrolledProject = {
      project_id: "path-5555666677778888",
      name: "My Café Project",
      primary_path: "/tmp/My Café Project",
      paths: ["/tmp/My Café Project"],
      origin: "https://github.com/example/cafe",
      created: "2026-12-24T00:00:00Z",
      exists: true,
      confirmed_memories: 0,
      observed_memories: 0,
      checkpoint_status: "absent",
      checkpoint_phase: "",
      checkpoint_task: "",
      checkpoint_updated: "",
      agents_md: "not rendered",
      claude_md: "not rendered",
      gemini_md: "not rendered",
      integration: "not-applied",
    };

    const mockPreview = {
      project_path: "/tmp/My Café Project",
      folder_name: "My Café Project",
      project_id: "path-5555666677778888",
      home: "/tmp/owlog-home",
      home_source: "default",
      home_exists: true,
      custom_home: null,
      is_git_repo: true,
      origin: "https://github.com/example/cafe",
      status: "new",
      recommended_action: "initialize",
      can_apply: true,
      blocking_reason: "",
      requires_share_confirmation: false,
      existing_project_id: null,
      share_with: null,
      duplicates: [],
      planned_creates: [
        ".owlog/project.json",
        "Project metadata (projects/path-5555666677778888/project.json)",
      ],
      will_modify_agents: false,
      will_install_skills: false,
      will_configure_mcp: false,
      will_enable_hooks: false,
      preview_digest: "a".repeat(64),
      approval_token: "b".repeat(64),
      approval_expires_in_secs: 120,
      writes: false,
    };

    let enrolled = false;
    invokeMock.mockImplementation((cmd: string) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "get_desktop_snapshot":
          return Promise.resolve(MOCK_SNAPSHOT);
        case "list_projects":
          return Promise.resolve({
            ...MOCK_PROJECTS,
            projects: enrolled ? [enrolledProject, ...MOCK_PROJECTS.projects] : MOCK_PROJECTS.projects,
          });
        case "pick_project_folder":
          return Promise.resolve("/tmp/My Café Project");
        case "preview_project_enrollment":
          return Promise.resolve(mockPreview);
        case "cancel_enrollment_preview":
          return Promise.resolve(true);
        case "confirm_project_enrollment":
          enrolled = true;
          return Promise.resolve({
            status: "enrolled",
            project_id: enrolledProject.project_id,
            project_path: enrolledProject.primary_path,
            folder_name: enrolledProject.name,
            home: "/tmp/owlog-home",
            home_source: "default",
            shared: false,
            created_files: mockPreview.planned_creates,
            writes: true,
          });
        case "open_registered_project_folder":
          return Promise.resolve(null);
        default:
          return Promise.resolve({});
      }
    });

    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());

    // Open folder button works for existing registered project
    fireEvent.click(screen.getByRole("button", { name: "Open folder" }));
    await waitFor(() =>
      expect(invokeMock).toHaveBeenCalledWith("open_registered_project_folder", {
        projectPath: "/tmp/demo-workspace",
      })
    );

    // Trigger Add Project -> opens preview modal -> cancel invalidates token
    fireEvent.click(screen.getByRole("button", { name: "Add Project" }));
    await waitFor(() => expect(screen.getByText("Review Project Setup")).toBeInTheDocument());
    expect(invokeMock).toHaveBeenCalledWith("pick_project_folder", { locale: "en" });
    expect(screen.getByText("My Café Project")).toBeInTheDocument();
    await assertNoAxeViolations(container);

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(invokeMock).toHaveBeenCalledWith("cancel_enrollment_preview", {
        approvalToken: "b".repeat(64),
      })
    );

    // Trigger Add Project again -> confirm enrolls and selects project
    fireEvent.click(screen.getByRole("button", { name: "Add Project" }));
    await waitFor(() => expect(screen.getByText("Review Project Setup")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Add Project" }));

    await waitFor(() => expect(screen.getByText(/My Café Project: Project connected/)).toBeInTheDocument());
    expect(invokeMock).toHaveBeenCalledWith("confirm_project_enrollment", {
      approvalToken: "b".repeat(64),
      projectPath: "/tmp/My Café Project",
      projectId: "path-5555666677778888",
      shareWith: null,
      previewDigest: "a".repeat(64),
    });
  });

  it("supports two-phase memory creation/supersede and checkpoint save + history inspection", async () => {
    invokeMock.mockImplementation((cmd: string, args?: Record<string, unknown>) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "get_desktop_snapshot":
          return Promise.resolve(MOCK_SNAPSHOT);
        case "list_projects":
          return Promise.resolve(MOCK_PROJECTS);
        case "list_memories":
          return Promise.resolve(MOCK_MEMORIES);
        case "get_checkpoints":
          return Promise.resolve(MOCK_CHECKPOINTS);
        case "get_checkpoint_detail":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            is_current: true,
            writes: false,
            checkpoint: MOCK_CHECKPOINTS.latest,
          });
        case "preview_memory_save": {
          const input = (args?.input ?? {}) as Record<string, unknown>;
          return Promise.resolve({
            scope: input.scope ?? "project",
            project_path: input.project_path ?? "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            home: "/tmp/owlog-home",
            home_source: "default",
            type: input.type ?? "decision",
            title: input.title ?? "Retry limit",
            body: input.body ?? "Cap retries at 4.",
            tags: input.tags ?? [],
            files: input.files ?? [],
            source: "user",
            trust: "confirmed",
            supersedes: input.supersedes ?? null,
            supersedes_target: null,
            trust_transition: "new_confirmed",
            duplicate_record_id: null,
            planned_changes: ["Save new confirmed project note"],
            preview_digest: "c".repeat(64),
            approval_token: "d".repeat(64),
            approval_expires_in_secs: 120,
            writes: false,
          });
        }
        case "confirm_memory_save":
          return Promise.resolve({
            status: "created",
            record_id: "20261224T010000Z-eeeeee",
            dedup: false,
            scope: "project",
            project_id: "path-1111222233334444",
            home: "/tmp/owlog-home",
            home_source: "default",
            source: "user",
            trust: "confirmed",
            superseded_id: null,
            writes: true,
          });
        case "preview_checkpoint_save":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            home: "/tmp/owlog-home",
            home_source: "default",
            phase: "11.5.2",
            current_task: "Ship memory and checkpoint UI",
            completed: ["Built dialogs"],
            incomplete: [],
            pending_decisions: [],
            approved_decisions: [],
            blockers: [],
            architecture_decisions: [],
            known_bugs: [],
            test_commands: [],
            test_results: [],
            next_action: "Run macOS app build",
            agent_source: "unknown",
            files: [],
            relevant_files: [],
            git: { branch: "main", commit: "714019f", status: "clean" },
            previous_checkpoint_id: "20261223T201000Z-cccccc",
            tests_executed: false,
            mechanical_preserved_note: "Git metadata is separate.",
            planned_changes: ["Save semantic checkpoint"],
            preview_digest: "e".repeat(64),
            approval_token: "f".repeat(64),
            approval_expires_in_secs: 120,
            writes: false,
          });
        case "confirm_checkpoint_save":
          return Promise.resolve({
            status: "saved",
            checkpoint_id: "20261224T010500Z-ffffff",
            project_id: "path-1111222233334444",
            project_path: "/tmp/demo-workspace",
            home: "/tmp/owlog-home",
            home_source: "default",
            phase: "11.5.2",
            current_task: "Ship memory and checkpoint UI",
            created_at: "2026-12-24T01:05:00Z",
            tests_executed: false,
            writes: true,
          });
        default:
          return Promise.resolve({});
      }
    });

    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());

    // 1. Memory: view previous versions + create note via two-phase preview/confirm
    fireEvent.click(screen.getByRole("button", { name: "Memory" }));
    await waitFor(() => expect(screen.getByText(/Previous versions \(1\)/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "New Note" }));
    fireEvent.change(await screen.findByLabelText("Short title"), { target: { value: "Retry limit" } });
    fireEvent.change(screen.getByLabelText("Details"), { target: { value: "Cap retries at 4." } });
    fireEvent.click(screen.getByRole("button", { name: "Preview Changes" }));
    await waitFor(() => expect(screen.getByText("Review Note Before Saving")).toBeInTheDocument());
    await assertNoAxeViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Save Note" }));
    await waitFor(() => expect(screen.getByText("Note saved to local memory.")).toBeInTheDocument());

    // 2. Checkpoints: save checkpoint via two-phase preview/confirm + inspect history
    fireEvent.click(screen.getByRole("button", { name: "Checkpoints" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save Checkpoint" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Save Checkpoint" }));
    fireEvent.change(await screen.findByLabelText(/Current task/), {
      target: { value: "Ship memory and checkpoint UI" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Checkpoint" }));
    await waitFor(() => expect(screen.getByText("Review Checkpoint Before Saving")).toBeInTheDocument());
    await assertNoAxeViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Save Checkpoint" }));
    await waitFor(() => expect(screen.getByText("Checkpoint saved cleanly.")).toBeInTheDocument());
  });

  it("enforces shared AGENTS.md confirmation and two-phase hook enable in Agents view", async () => {
    invokeMock.mockImplementation((cmd: string) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "get_desktop_snapshot":
          return Promise.resolve(MOCK_SNAPSHOT);
        case "list_projects":
          return Promise.resolve(MOCK_PROJECTS);
        case "get_project_agents":
          return Promise.resolve({
            ...MOCK_AGENTS,
            instruction_files: [
              {
                filename: "AGENTS.md",
                state: "644",
                status: "up_to_date",
                needs_repair: false,
                has_user_content: true,
                user_content_excerpt: "# Team Rules",
                backup_available: true,
                shared_readers: ["codex", "codex-desktop", "grok", "antigravity"],
              },
            ],
            hook_statuses: [
              {
                agent: "antigravity",
                supported: true,
                mode: "automatic",
                status: "absent",
                path: ".agents/hooks.json",
                events: ["SessionStart", "Stop"],
                rollback_available: false,
                error: "",
                live_verified_note: "Antigravity CLI is live-verified on macOS only.",
              },
              {
                agent: "gemini",
                supported: false,
                mode: "manual",
                status: "manual",
                path: null,
                events: [],
                rollback_available: false,
                error: "",
                live_verified_note: "Automatic hooks are disabled; use manual resume.",
              },
            ],
          });
        case "preview_agent_integration":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            home: "/tmp/owlog-home",
            home_source: "default",
            agent: "antigravity",
            operation: "disconnect",
            merge: false,
            launcher_state: "ok",
            managed_region_chars: 644,
            managed_region_preview: "",
            files: [
              {
                filename: "AGENTS.md",
                current_state: "644",
                current_status: "up_to_date",
                planned_action: "remove_region",
                has_user_content: true,
                user_content_excerpt: "# Team Rules",
                backup_available: true,
                shared_readers: ["codex", "codex-desktop", "grok", "antigravity"],
                other_affected_hosts: ["codex", "codex-desktop", "grok"],
              },
            ],
            shared_impact: {
              is_shared: true,
              affected_files: ["AGENTS.md"],
              affected_hosts: ["antigravity", "codex", "codex-desktop", "grok"],
              other_hosts: ["codex", "codex-desktop", "grok"],
              requires_shared_confirmation: true,
              warning: "AGENTS.md is shared with Codex CLI, Codex Desktop, Grok Build.",
            },
            needs_merge_opt_in: false,
            can_apply: true,
            blocking_reason: "",
            enrollment_note: "Connecting writes project-local instructions only.",
            live_verified_note: "Antigravity CLI is live-verified on macOS only.",
            preview_digest: "e".repeat(64),
            approval_token: "f".repeat(64),
            approval_expires_in_secs: 120,
            writes: false,
          });
        case "confirm_agent_integration":
          return Promise.resolve({
            status: "applied",
            agent: "antigravity",
            operation: "disconnect",
            project_id: "path-1111222233334444",
            project_path: "/tmp/demo-workspace",
            home: "/tmp/owlog-home",
            home_source: "default",
            results: [{ filename: "AGENTS.md", outcome: "removed" }],
            writes: true,
          });
        case "preview_hook_change":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            home: "/tmp/owlog-home",
            home_source: "default",
            agent: "antigravity",
            operation: "enable",
            supported: true,
            status: "absent",
            planned_action: "create_hook_file",
            hook_file: ".agents/hooks.json",
            events: ["SessionStart", "Stop"],
            has_existing_config: false,
            configuration_preview: '{"owlog":{}}',
            can_apply: true,
            blocking_reason: "",
            global_config_note: "Writes a project-local hook file only. Global assistant settings are never modified.",
            live_verified_note: "Antigravity CLI is live-verified on macOS only.",
            preview_digest: "9".repeat(64),
            approval_token: "8".repeat(64),
            approval_expires_in_secs: 120,
            writes: false,
          });
        case "confirm_hook_change":
          return Promise.resolve({
            status: "managed",
            agent: "antigravity",
            operation: "enable",
            project_id: "path-1111222233334444",
            project_path: "/tmp/demo-workspace",
            home: "/tmp/owlog-home",
            home_source: "default",
            hook_file: ".agents/hooks.json",
            events: ["SessionStart", "Stop"],
            writes: true,
          });
        default:
          return Promise.resolve({});
      }
    });

    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Agents" }));
    await waitFor(() => expect(screen.getByText("CLI live-verified v1.6.3 (macOS)")).toBeInTheDocument());

    // 1. Shared AGENTS.md disconnect blocks Confirm until shared-impact checkbox is ticked
    fireEvent.click(screen.getAllByRole("button", { name: "Disconnect" })[0]);
    await waitFor(() => expect(screen.getByText("Shared instruction file impact")).toBeInTheDocument());
    const confirmDisconnect = screen.getByRole("button", { name: "Confirm & Disconnect" });
    expect(confirmDisconnect).toBeDisabled();
    await assertNoAxeViolations(container);

    fireEvent.click(
      screen.getByLabelText("I understand this change also affects the other listed assistants sharing this file.")
    );
    expect(confirmDisconnect).not.toBeDisabled();
    fireEvent.click(confirmDisconnect);
    await waitFor(() =>
      expect(
        screen.getByText("Owlog managed instructions removed while preserving your own text.")
      ).toBeInTheDocument()
    );

    // 2. Lifecycle hook enable preview & confirm
    fireEvent.click(screen.getAllByRole("button", { name: "Enable automatic handoff" })[0]);
    await waitFor(() => expect(screen.getByText(".agents/hooks.json")).toBeInTheDocument());
    await assertNoAxeViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Enable Handoff" }));
    await waitFor(() =>
      expect(screen.getByText("Project-local automatic handoff hooks enabled.")).toBeInTheDocument()
    );
  });

  it("enforces online consent preview, MCP read-only overview, and repo compare in Discover view", async () => {
    invokeMock.mockImplementation((cmd: string) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "get_desktop_snapshot":
          return Promise.resolve(MOCK_SNAPSHOT);
        case "list_projects":
          return Promise.resolve(MOCK_PROJECTS);
        case "preview_online_discovery":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            online_needed: true,
            abstention_reason: "",
            task_class: "external service integration",
            profile: "quick",
            categories: ["mcp", "repos"],
            stack: ["react"],
            existing: [],
            memory: [],
            needs: ["live service access"],
            skipped: { skills: "no distinct task need" },
            services: [
              {
                host: "registry.modelcontextprotocol.io",
                category: "mcp",
                purpose: "Read-only official MCP Registry /v0.1 metadata lookup",
                transmitted_terms: ["postgres"],
              },
            ],
            transmitted_terms: { mcp: ["postgres"] },
            reasons: ["MCP: live service access"],
            never_transmitted: ["Raw project files or source code", "Project or global memory notes"],
            budget: { requests: 8, response_bytes: 524288, seconds: 12 },
            plan_digest: "c".repeat(64),
            consent_token: "d".repeat(64),
            consent_expires_in_secs: 120,
            writes: false,
            network: "disabled",
          });
        case "run_online_discovery":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            online: true,
            rate_limited: false,
            writes: false,
            text: "Mode: online\n- MCP: io.github.modelcontextprotocol/server-postgres\n",
            report: {
              mode: "online",
              task_class: "external service integration",
              stack: ["react"],
              existing: [],
              decision: "review recommendations",
              next_action: "Review permissions and licensing before configuring a server.",
              recommendations: [
                {
                  category: "mcp",
                  name: "io.github.modelcontextprotocol/server-postgres",
                  why: "live service access",
                  evidence: "Registry metadata, inferred fit.",
                  next: "Review permissions and licensing before configuring a server.",
                  details: {
                    classification: "MCP Server",
                    license: "Unknown (verify upstream repository)",
                    maintenance: "1.2.0",
                    compatibility: "Inferred fit",
                    evidence_level: "inferred",
                    security: "Registry presence is not a security endorsement.",
                    overlap: "None",
                    source: "https://registry.modelcontextprotocol.io",
                    limitations: "Read-only inspection and config diff only.",
                  },
                },
              ],
            },
          });
        case "get_mcp_overview":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            network: "disabled",
            writes: false,
            executed: false,
            credentials_exposed: false,
            security_note: "Read-only MCP inspection: server names only.",
            agents: [
              {
                agent: "antigravity",
                support: "declared",
                source: "builtin docs",
                version_observed: "1.6.3",
                project_path: ".agents/mcp_config.json",
                global_path: "~/.gemini/config/mcp_config.json",
                project_servers: ["local-postgres"],
                global_servers: [],
                notes: [],
              },
            ],
          });
        case "cancel_approval":
          return Promise.resolve(true);
        default:
          return Promise.resolve({});
      }
    });

    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Discover" }));
    const taskInput = await screen.findByPlaceholderText("Describe what you are building or investigating…");
    fireEvent.change(taskInput, { target: { value: "Connect live postgres database via MCP" } });

    // Open explicit online consent preview -> verify services, sanitized terms, and axe
    fireEvent.click(screen.getByRole("button", { name: "Search Online…" }));
    await waitFor(() => expect(screen.getByText("Approve One-Time Online Search")).toBeInTheDocument());
    expect(screen.getByText("registry.modelcontextprotocol.io")).toBeInTheDocument();
    expect(screen.getByText("postgres")).toBeInTheDocument();
    await assertNoAxeViolations(container);

    // Approve one-time search -> displays structured recommendation card
    fireEvent.click(screen.getByRole("button", { name: "Approve & Search Online" }));
    await waitFor(() =>
      expect(screen.getByText("io.github.modelcontextprotocol/server-postgres")).toBeInTheDocument()
    );
    expect(screen.getByText(/Stars are informational only/)).toBeInTheDocument();

    // Switch to MCP Servers sub-tab -> displays offline read-only overview
    fireEvent.click(screen.getByRole("button", { name: "MCP Servers" }));
    await waitFor(() => expect(screen.getByText("local-postgres")).toBeInTheDocument());
    await assertNoAxeViolations(container);
  });

  it("completes desktop skill quarantine, inspection, explicit install, and shared-owner detach", async () => {
    const sha1 = "1".repeat(40);
    const dig1 = "a".repeat(64);
    let installed = false;
    invokeMock.mockImplementation((cmd: string) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "get_desktop_snapshot":
          return Promise.resolve(MOCK_SNAPSHOT);
        case "list_projects":
          return Promise.resolve(MOCK_PROJECTS);
        case "get_project_agents":
          return Promise.resolve(MOCK_AGENTS);
        case "list_project_skills":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            supported_agents: ["antigravity", "codex", "claude", "grok", "gemini"],
            note: "Only Owlog-managed skills are listed.",
            writes: false,
            network: "disabled",
            quarantined: [],
            installed: installed
              ? [
                  {
                    name: "clean-checklist",
                    repository: "acme/skills",
                    commit_sha: sha1,
                    skill_path: "skills/clean/SKILL.md",
                    digest: dig1,
                    previous_digest: null,
                    destination: ".agents/skills/clean-checklist",
                    owners: ["antigravity", "codex"],
                    shared_destination: true,
                    shared_hosts: ["codex", "antigravity"],
                    installed_at: "2026-12-24T00:00:00Z",
                    license_name: "MIT",
                    license_status: "known-permissive",
                    security: "no-known-blocker",
                    integrity_match: true,
                    integrity_status: "verified",
                    rollback_allowed: false,
                    file_count: 2,
                  },
                ]
              : [],
          });
        case "preview_skill_quarantine":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            repository: "acme/skills",
            commit_sha: sha1,
            skill_path: "skills/clean/SKILL.md",
            services: [
              {
                host: "api.github.com",
                category: "skills",
                purpose: "Read pinned commit & tree metadata",
                transmitted_terms: ["acme/skills", sha1],
              },
            ],
            never_transmitted: ["Raw project files or source code"],
            limits: { max_files: 20, max_file_bytes: 65536, max_total_bytes: 262144, max_depth: 4, max_requests: 12, max_seconds: 30 },
            plan_digest: "b".repeat(64),
            consent_token: "c".repeat(64),
            consent_expires_in_secs: 120,
            writes: false,
            network: "disabled",
          });
        case "run_skill_quarantine":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            digest: dig1,
            name: "clean-checklist",
            repository: "acme/skills",
            commit_sha: sha1,
            skill_path: "skills/clean/SKILL.md",
            license_name: "MIT",
            license_status: "known-permissive",
            security: "no-known-blocker",
            findings: [],
            self_contained: true,
            install_allowed: true,
            file_count: 2,
            requests: 4,
            writes: true,
            network: "enabled",
          });
        case "inspect_quarantined_skill":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            digest: dig1,
            name: "clean-checklist",
            repository: "acme/skills",
            commit_sha: sha1,
            tree_sha: "e".repeat(40),
            skill_path: "skills/clean/SKILL.md",
            target_agent: "antigravity",
            target_destination: ".agents/skills/clean-checklist",
            adapter_note: "Shared .agents/skills destination (with Codex CLI).",
            license_name: "MIT",
            license_status: "known-permissive",
            security: "no-known-blocker",
            findings: [],
            self_contained: true,
            install_allowed: true,
            passed_checks: ["Pinned commit verified", "Permissive license marker detected (MIT)"],
            warnings: [],
            rejected_reasons: [],
            unknown_items: ["Static inspection is not a guarantee of complete safety."],
            files: [{ path: "SKILL.md", sha256: dig1, bytes: 120, executable: false, excerpt: "# Clean Checklist" }],
            shared_impact: {
              is_shared_destination: true,
              shared_hosts: ["codex", "antigravity"],
              existing_owners: [],
              existing_digest: "",
              same_digest_attach: false,
              conflicting_owner_block: false,
              warning: ".agents/skills is shared with Codex CLI.",
            },
            destination_state: "absent",
            can_approve_and_install: true,
            blocking_reason: "",
            approval_preview_digest: "d".repeat(64),
            approval_token: "f".repeat(64),
            approval_expires_in_secs: 120,
            inspection_disclaimer: "static text scan, not a safety guarantee",
            writes: false,
            network: "disabled",
          });
        case "confirm_skill_install":
          installed = true;
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            action: "installed",
            digest: dig1,
            destination: ".agents/skills/clean-checklist",
            owners: ["antigravity"],
            verified: true,
            writes: true,
          });
        case "preview_skill_manage":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            name: "clean-checklist",
            destination: ".agents/skills/clean-checklist",
            operation: "remove",
            agent: "codex",
            owners: ["antigravity", "codex"],
            remaining_owners: ["antigravity"],
            current_digest: dig1,
            previous_digest: null,
            integrity_match: true,
            planned_action: "detach_owner",
            can_apply: true,
            blocking_reason: "",
            preview_digest: "7".repeat(64),
            approval_token: "6".repeat(64),
            approval_expires_in_secs: 120,
            writes: false,
          });
        case "confirm_skill_manage":
          return Promise.resolve({
            project_path: "/tmp/demo-workspace",
            project_id: "path-1111222233334444",
            action: "detached",
            destination: ".agents/skills/clean-checklist",
            restored: null,
            removed_agent: "codex",
            remaining_owners: ["antigravity"],
            writes: true,
          });
        case "cancel_approval":
          return Promise.resolve(true);
        default:
          return Promise.resolve({});
      }
    });

    const { container } = render(<App />);
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());

    // 1. Open Agents -> Installed Skills -> Quarantine Pinned Skill
    fireEvent.click(screen.getByRole("button", { name: "Agents" }));
    await waitFor(() => expect(screen.getByText("Installed Skills")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Quarantine Pinned Skill…" }));

    fireEvent.change(await screen.findByLabelText("GitHub repository (owner/repo)"), {
      target: { value: "acme/skills" },
    });
    fireEvent.change(screen.getByLabelText("Pinned 40-character commit SHA"), {
      target: { value: sha1 },
    });
    fireEvent.change(screen.getByLabelText("Relative SKILL.md path"), {
      target: { value: "skills/clean/SKILL.md" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Quarantine Download" }));
    await waitFor(() => expect(screen.getByText("Approve & Download to Quarantine")).toBeInTheDocument());
    await assertNoAxeViolations(container);

    // 2. Approve quarantine download -> transitions to Inspection & Explicit Install
    fireEvent.click(screen.getByRole("button", { name: "Approve & Download to Quarantine" }));
    await waitFor(() => expect(screen.getByText("Inspect Quarantined Skill")).toBeInTheDocument());
    expect(screen.getByText("Passed static checks")).toBeInTheDocument();
    await assertNoAxeViolations(container);

    fireEvent.click(screen.getByRole("button", { name: "Approve & Install Skill" }));
    await waitFor(() => expect(screen.getByText("Skill approved and installed cleanly.")).toBeInTheDocument());

    // 3. Shared ownership detach for Codex CLI
    await waitFor(() => expect(screen.getByRole("button", { name: "Detach Codex CLI" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Detach Codex CLI" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirm & Detach Assistant" })).toBeInTheDocument());
    await assertNoAxeViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Confirm & Detach Assistant" }));
    await waitFor(() =>
      expect(
        screen.getByText("Assistant ownership detached without removing files used by another assistant.")
      ).toBeInTheDocument()
    );
  });

  it("renders long Windows project paths with segment breaks and passes Turkish locale to folder picker", async () => {
    const longPath =
      "C:\\Users\\User\\AppData\\Local\\owlog-win-validation-11.6.3\\projects\\atlas-web-git";
    window.localStorage.setItem("owlogbrain.locale", "tr");

    invokeMock.mockImplementation((cmd: string) => {
      switch (cmd) {
        case "get_launch_preview_options":
          return Promise.resolve({ view: null, theme: null, lang: null });
        case "list_projects":
          return Promise.resolve({
            ...MOCK_PROJECTS,
            projects: [
              {
                ...MOCK_PROJECTS.projects[0],
                name: "atlas-web-git",
                primary_path: longPath,
                paths: [longPath],
              },
            ],
          });
        case "pick_project_folder":
          return Promise.resolve(null);
        default:
          return Promise.resolve({});
      }
    });

    render(<App />);
    const pathEl = await screen.findByTitle(longPath);
    expect(pathEl.textContent).toBe(longPath);
    expect(pathEl.className).not.toContain("break-all");
    expect(pathEl.querySelectorAll("wbr").length).toBeGreaterThanOrEqual(5);

    fireEvent.click(screen.getByRole("button", { name: "Proje Ekle" }));
    await waitFor(() =>
      expect(invokeMock).toHaveBeenCalledWith("pick_project_folder", { locale: "tr" })
    );
  });
});
