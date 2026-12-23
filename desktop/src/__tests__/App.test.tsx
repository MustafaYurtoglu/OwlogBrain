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
  counts: { confirmed: 1, observed: 1, global: 0, superseded: 0 },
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

    // 1. Projects (default)
    await waitFor(() => expect(screen.getByText("demo-workspace")).toBeInTheDocument());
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
    await waitFor(() => expect(screen.getByText("Codex CLI")).toBeInTheDocument());
    expect(screen.getByText("Google Antigravity")).toBeInTheDocument();
    expect(screen.getByText("v1.6.3")).toBeInTheDocument();
    expect(screen.getAllByText("Connected to project").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("Not connected").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Hooks available").length).toBeGreaterThan(0);
    expect(screen.getByText(/Gemini CLI.*Supported.*Manual resume/)).toBeInTheDocument();
    await assertNoAxeViolations(container);

    // 5. Discover — runs offline analysis without network
    fireEvent.click(screen.getByRole("button", { name: "Discover" }));
    const input = await screen.findByPlaceholderText("Describe what you are building or investigating…");
    fireEvent.change(input, { target: { value: "Plan read-only view" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze Offline" }));
    await waitFor(() => expect(screen.getByText(/Local plan only/)).toBeInTheDocument());
    await assertNoAxeViolations(container);

    // 6. Settings — switches Light/Dark theme and English/Turkish localization live
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => expect(screen.getByText("Appearance")).toBeInTheDocument());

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
});
