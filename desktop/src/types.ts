export type ThemePreference = "system" | "light" | "dark";
export type Locale = "en" | "tr";
export type NavView = "projects" | "memory" | "checkpoints" | "agents" | "discover" | "settings";

export interface DetectedAgent {
  id: string;
  support: string;
  binary: string | null;
  app: string | null;
  bundle: string | null;
  version?: string | null;
  reads: string;
  hooks_support?: string;
  skills_dir?: string | null;
  mcp_support?: string;
  detected: boolean;
  executed: boolean;
}

export interface DesktopSnapshot {
  engine_version: string;
  protocol_version: string;
  mode: string;
  status: string;
  python_version: string;
  sqlite_version: string;
  fts5: boolean;
  fts5vocab: boolean;
  os_platform: string;
  arch: string;
  runtime_source: string;
  transport: string;
  offline_only: boolean;
  listening_network_ports: boolean;
  telemetry: boolean;
  writes_enabled: boolean;
  allowlisted_methods: string[];
  memory_home_source: string;
  memory_home_exists: boolean;
  agents_executed: boolean;
  agents_writes: boolean;
  agents: DetectedAgent[];
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  primary_path: string;
  paths: string[];
  origin: string | null;
  created: string;
  exists: boolean;
  confirmed_memories: number;
  observed_memories: number;
  checkpoint_status: string;
  checkpoint_phase: string;
  checkpoint_task: string;
  checkpoint_updated: string;
  agents_md: string;
  claude_md: string;
  gemini_md?: string;
  integration: string;
}

export interface ProjectsListResult {
  home_source: string;
  home_exists: boolean;
  projects: ProjectSummary[];
  writes: boolean;
}

export interface ProjectAgentsResult {
  project_path: string | null;
  project_id: string | null;
  integration: string;
  agents_md: string;
  claude_md: string;
  gemini_md?: string;
  hooks: string;
  launcher_state: string;
  executed: boolean;
  writes: boolean;
  agents: DetectedAgent[];
}

export interface MemoryRecordItem {
  id: string;
  type: string;
  scope: string;
  title: string;
  created: string;
  updated: string;
  source: string;
  trust: string;
  tags: string[];
  files: string[];
  body: string;
  untrusted: boolean;
}

export interface MemoryCounts {
  confirmed: number;
  observed: number;
  global: number;
  superseded: number;
}

export interface MemoryListResult {
  project_id: string | null;
  records: MemoryRecordItem[];
  counts: MemoryCounts;
  writes: boolean;
}

export interface MemoryRecallResult {
  project_id: string | null;
  scope: string;
  records: number;
  chars: number;
  budget_chars: number;
  budget_exceeded: boolean;
  latency_ms: number;
  included_ids: string[];
  verified_files: string[];
  stale_refs: string[];
  text: string;
  writes: boolean;
}

export interface CheckpointHistoryItem {
  checkpoint_id: string;
  created_at?: string;
  phase?: string;
  current_task?: string;
  schema?: number | string;
  current: boolean;
}

export interface CheckpointsBundleResult {
  project_path: string;
  history: {
    current?: string;
    retention?: number;
    checkpoints?: CheckpointHistoryItem[];
    note?: string;
  };
  latest: {
    status?: string;
    checkpoint_id?: string;
    created_at?: string;
    phase?: string;
    current_task?: string;
    next_action?: string;
    agent_source?: string;
    reasons?: string[];
    completed?: string[];
    incomplete?: string[];
    blockers?: string[];
    pending_decisions?: string[];
    relevant_files?: Array<{ path: string; present?: boolean }>;
    git?: { commit?: string; branch?: string; status?: string };
    untrusted?: string;
  };
  resume: Record<string, unknown>;
  resume_text: string;
  writes: boolean;
}

export interface OfflineDiscoveryResult {
  project_path: string;
  online: boolean;
  report: {
    task?: string;
    intent?: string;
    stack?: string[];
    named_targets?: string[];
    needs?: Array<[string, string]>;
    skipped?: Record<string, string>;
    next_action?: string;
    tooling?: Record<string, unknown>;
  };
  text: string;
  writes: boolean;
}

export interface LaunchPreviewOptions {
  view: NavView | null;
  theme: ThemePreference | null;
  lang: Locale | null;
}

export interface DuplicateProjectCandidate {
  project_id: string;
  name: string;
  paths: string[];
  origin: string | null;
}

export interface ProjectEnrollmentPreview {
  project_path: string;
  folder_name: string;
  project_id: string;
  home: string;
  home_source: string;
  home_exists: boolean;
  custom_home: string | null;
  is_git_repo: boolean;
  origin: string | null;
  status: string;
  recommended_action: string;
  can_apply: boolean;
  blocking_reason: string;
  requires_share_confirmation: boolean;
  existing_project_id: string | null;
  share_with: string | null;
  duplicates: DuplicateProjectCandidate[];
  planned_creates: string[];
  will_modify_agents: boolean;
  will_install_skills: boolean;
  will_configure_mcp: boolean;
  will_enable_hooks: boolean;
  preview_digest: string;
  approval_token: string | null;
  approval_expires_in_secs: number | null;
  writes: boolean;
}

export interface ProjectEnrollmentResult {
  status: string;
  project_id: string;
  project_path: string;
  folder_name: string;
  home: string;
  home_source: string;
  shared: boolean;
  created_files: string[];
  writes: boolean;
}

export interface WorkerError {
  code: string;
  message: string;
  actionable_hint: string;
  diagnostics: string[];
}
