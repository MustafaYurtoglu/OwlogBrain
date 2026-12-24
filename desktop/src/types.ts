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

export interface InstructionFileStatus {
  filename: string;
  state: string;
  status: string;
  needs_repair: boolean;
  has_user_content: boolean;
  user_content_excerpt: string;
  backup_available: boolean;
  shared_readers: string[];
}

export interface AgentHookStatus {
  agent: string;
  supported: boolean;
  mode: "automatic" | "manual" | string;
  status: string;
  path: string | null;
  events: string[];
  rollback_available: boolean;
  error: string;
  live_verified_note: string;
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
  instruction_files?: InstructionFileStatus[];
  hook_statuses?: AgentHookStatus[];
  executed: boolean;
  writes: boolean;
  agents: DetectedAgent[];
}

export type AgentIntegrationOperation = "connect" | "repair" | "disconnect" | "rollback";
export type HookManageOperation = "enable" | "disable";

export interface AgentIntegrationFilePlan {
  filename: string;
  current_state: string;
  current_status: string;
  planned_action: string;
  has_user_content: boolean;
  user_content_excerpt: string;
  backup_available: boolean;
  shared_readers: string[];
  other_affected_hosts: string[];
}

export interface SharedInstructionImpact {
  is_shared: boolean;
  affected_files: string[];
  affected_hosts: string[];
  other_hosts: string[];
  requires_shared_confirmation: boolean;
  warning: string;
}

export interface AgentIntegrationPreview {
  project_path: string;
  project_id: string;
  home: string;
  home_source: string;
  agent: string;
  operation: AgentIntegrationOperation;
  merge: boolean;
  launcher_state: string;
  managed_region_chars: number;
  managed_region_preview: string;
  files: AgentIntegrationFilePlan[];
  shared_impact: SharedInstructionImpact;
  needs_merge_opt_in: boolean;
  can_apply: boolean;
  blocking_reason: string;
  enrollment_note: string;
  live_verified_note: string;
  preview_digest: string;
  approval_token: string | null;
  approval_expires_in_secs: number | null;
  writes: boolean;
}

export interface AgentIntegrationOutcome {
  filename: string;
  outcome: string;
}

export interface AgentIntegrationResult {
  status: string;
  agent: string;
  operation: AgentIntegrationOperation;
  project_id: string;
  project_path: string;
  home: string;
  home_source: string;
  results: AgentIntegrationOutcome[];
  writes: boolean;
}

export interface HookChangePreview {
  project_path: string;
  project_id: string;
  home: string;
  home_source: string;
  agent: string;
  operation: HookManageOperation;
  supported: boolean;
  status: string;
  planned_action: string;
  hook_file: string | null;
  events: string[];
  has_existing_config: boolean;
  configuration_preview: string;
  can_apply: boolean;
  blocking_reason: string;
  global_config_note: string;
  live_verified_note: string;
  preview_digest: string;
  approval_token: string | null;
  approval_expires_in_secs: number | null;
  writes: boolean;
}

export interface HookChangeResult {
  status: string;
  agent: string;
  operation: HookManageOperation;
  project_id: string;
  project_path: string;
  home: string;
  home_source: string;
  hook_file: string | null;
  events: string[];
  writes: boolean;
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
  supersedes?: string[];
  valid_to?: string | null;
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
  superseded_records?: MemoryRecordItem[];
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

export interface DiscoveryRecommendationDetails {
  classification?: string;
  license?: string;
  maintenance?: string;
  compatibility?: string;
  evidence_level?: "verified" | "inferred" | "unknown" | string;
  security?: string;
  overlap?: string;
  source?: string;
  skill_path?: string;
  revision?: string;
  limitations?: string;
  stars?: number | null;
}

export interface DiscoveryRecommendation {
  category: "skills" | "mcp" | "repos" | string;
  name: string;
  why: string;
  evidence: string;
  revision?: string;
  next: string;
  details?: DiscoveryRecommendationDetails;
}

export interface DiscoveryReport {
  mode?: string;
  profile?: string;
  task_class?: string;
  intent?: string;
  read_only?: boolean;
  stack?: string[];
  target?: string[];
  memory?: string[];
  existing?: string[];
  needs?: string[];
  recommendations?: DiscoveryRecommendation[];
  searched?: string[];
  skipped?: Record<string, string>;
  decision?: string;
  duplicates_removed?: number;
  requests?: number;
  response_bytes?: number;
  elapsed_ms?: number;
  warnings?: string[];
  next_action?: string;
  approval?: string;
  inspect_first?: string[];
  readiness_gaps?: string[];
  local_skills?: Array<{ name: string; path: string }>;
}

export interface OfflineDiscoveryResult {
  project_path: string;
  online: boolean;
  rate_limited?: boolean;
  report: DiscoveryReport;
  text: string;
  writes: boolean;
}

export interface OutboundServiceNotice {
  host: string;
  category: string;
  purpose: string;
  transmitted_terms: string[];
}

export interface DiscoveryBudgetInfo {
  requests: number;
  response_bytes: number;
  seconds: number;
}

export interface OnlineDiscoveryPreview {
  project_path: string;
  online_needed: boolean;
  abstention_reason: string;
  task_class: string;
  profile: string;
  categories: string[];
  stack: string[];
  existing: string[];
  memory: string[];
  needs: string[];
  skipped: Record<string, string>;
  services: OutboundServiceNotice[];
  transmitted_terms: Record<string, string[]>;
  reasons: string[];
  never_transmitted: string[];
  budget: DiscoveryBudgetInfo;
  plan_digest: string;
  consent_token: string | null;
  consent_expires_in_secs: number | null;
  writes: boolean;
  network: string;
}

export interface McpAgentOverview {
  agent: string;
  support: string;
  source: string;
  version_observed: string;
  project_path: string;
  global_path: string;
  project_servers: string[];
  global_servers: string[];
  notes: string[];
}

export interface McpOverviewResult {
  project_path: string;
  agents: McpAgentOverview[];
  network: string;
  writes: boolean;
  executed: boolean;
  credentials_exposed: boolean;
  security_note: string;
}

export interface McpInspectPreview {
  project_path: string;
  identifier: string;
  agent: string;
  services: OutboundServiceNotice[];
  never_transmitted: string[];
  plan_digest: string;
  consent_token: string;
  consent_expires_in_secs: number;
  writes: boolean;
  executed: boolean;
  network: string;
}

export interface McpInspectResult {
  project_path: string;
  identifier: string;
  agent: string;
  found: boolean;
  record: Record<string, unknown> | null;
  diff: Record<string, unknown>;
  errors: string[];
  rate_limited: boolean;
  writes: boolean;
  executed: boolean;
  network: string;
}

export interface RepoInspectPreview {
  identifiers: string[];
  compare: boolean;
  services: OutboundServiceNotice[];
  never_transmitted: string[];
  plan_digest: string;
  consent_token: string;
  consent_expires_in_secs: number;
  writes: boolean;
  executed: boolean;
  network: string;
}

export interface RepoInspectRow {
  repository: string;
  status?: string;
  classification?: string;
  license?: string | null;
  maintenance?: string;
  compatibility?: string;
  integration_complexity?: string;
  default_branch?: string | null;
  latest_release_date?: string | null;
  archived?: boolean | null;
  stars?: number | null;
  revision?: string | null;
  pinned_readme?: boolean;
  findings?: string[];
  task_matches?: string[];
  technology_matches?: string[];
  score?: number;
}

export interface RepoInspectResult {
  identifiers: string[];
  compare: boolean;
  report: {
    action?: string;
    decision?: string;
    repositories?: RepoInspectRow[];
    requests?: number;
    response_bytes?: number;
    stopped?: string | null;
    warnings?: string[];
  };
  text: string;
  rate_limited: boolean;
  writes: boolean;
  executed: boolean;
  network: string;
}

export interface InstalledSkillItem {
  name: string;
  repository: string;
  commit_sha: string;
  skill_path: string;
  digest: string;
  previous_digest: string | null;
  destination: string;
  owners: string[];
  shared_destination: boolean;
  shared_hosts: string[];
  installed_at: string;
  license_name: string;
  license_status: string;
  security: string;
  integrity_match: boolean;
  integrity_status: "verified" | "modified_or_missing" | string;
  rollback_allowed: boolean;
  file_count: number;
}

export interface QuarantinedSkillSummary {
  digest: string;
  name: string;
  repository: string;
  commit_sha: string;
  skill_path: string;
  license_name: string;
  license_status: string;
  security: string;
  findings: string[];
  self_contained: boolean;
  install_allowed: boolean;
  file_count: number;
  tampered: boolean;
  error: string;
}

export interface SkillsListResult {
  project_path: string;
  project_id: string;
  installed: InstalledSkillItem[];
  quarantined: QuarantinedSkillSummary[];
  supported_agents: string[];
  note: string;
  writes: boolean;
  network: string;
}

export interface SkillsVerifyResult {
  project_path: string;
  results: Array<{ destination: string; digest: string; match: boolean }>;
  all_verified: boolean;
  writes: boolean;
  network: string;
}

export interface SkillQuarantineLimits {
  max_files: number;
  max_file_bytes: number;
  max_total_bytes: number;
  max_depth: number;
  max_requests: number;
  max_seconds: number;
}

export interface SkillQuarantinePreview {
  project_path: string;
  project_id: string;
  repository: string;
  commit_sha: string;
  skill_path: string;
  services: OutboundServiceNotice[];
  never_transmitted: string[];
  limits: SkillQuarantineLimits;
  plan_digest: string;
  consent_token: string;
  consent_expires_in_secs: number;
  writes: boolean;
  network: string;
}

export interface SkillQuarantineResult {
  project_path: string;
  project_id: string;
  digest: string;
  name: string;
  repository: string;
  commit_sha: string;
  skill_path: string;
  license_name: string;
  license_status: string;
  security: string;
  findings: string[];
  self_contained: boolean;
  install_allowed: boolean;
  file_count: number;
  requests: number;
  writes: boolean;
  network: string;
}

export interface QuarantinedSkillFile {
  path: string;
  sha256: string;
  bytes: number;
  executable: boolean;
  excerpt: string;
}

export interface SkillSharedImpact {
  is_shared_destination: boolean;
  shared_hosts: string[];
  existing_owners: string[];
  existing_digest: string;
  same_digest_attach: boolean;
  conflicting_owner_block: boolean;
  warning: string;
}

export interface SkillInspectReport {
  project_path: string;
  project_id: string;
  digest: string;
  name: string;
  repository: string;
  commit_sha: string;
  tree_sha: string;
  skill_path: string;
  target_agent: string;
  target_destination: string;
  adapter_note: string;
  license_name: string;
  license_status: string;
  security: string;
  findings: string[];
  self_contained: boolean;
  install_allowed: boolean;
  passed_checks: string[];
  warnings: string[];
  rejected_reasons: string[];
  unknown_items: string[];
  files: QuarantinedSkillFile[];
  shared_impact: SkillSharedImpact;
  destination_state: string;
  can_approve_and_install: boolean;
  blocking_reason: string;
  approval_preview_digest: string;
  approval_token: string | null;
  approval_expires_in_secs: number | null;
  inspection_disclaimer: string;
  writes: boolean;
  network: string;
}

export interface SkillInstallResult {
  project_path: string;
  project_id: string;
  action: string;
  digest: string;
  destination: string;
  owners: string[];
  verified: boolean;
  writes: boolean;
}

export interface SkillManagePreview {
  project_path: string;
  project_id: string;
  name: string;
  destination: string;
  operation: "rollback" | "remove";
  agent: string;
  owners: string[];
  remaining_owners: string[];
  current_digest: string;
  previous_digest: string | null;
  integrity_match: boolean;
  planned_action: string;
  can_apply: boolean;
  blocking_reason: string;
  preview_digest: string;
  approval_token: string | null;
  approval_expires_in_secs: number | null;
  writes: boolean;
}

export interface SkillManageResult {
  project_path: string;
  project_id: string;
  action: string;
  destination: string;
  restored: string | null;
  removed_agent: string | null;
  remaining_owners: string[];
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

export type MemoryNoteType = "decision" | "fact" | "preference" | "question" | "checkpoint";

export interface MemorySaveInput {
  scope: "project" | "global";
  project_path: string | null;
  type: MemoryNoteType;
  title: string;
  body: string;
  tags: string[];
  files: string[];
  supersedes: string | null;
}

export interface SupersedesTarget {
  id: string;
  title: string;
  type: string;
  source: string;
  trust: string;
  updated: string;
}

export interface MemorySavePreview {
  scope: "project" | "global";
  project_path: string | null;
  project_id: string | null;
  home: string;
  home_source: string;
  type: MemoryNoteType;
  title: string;
  body: string;
  tags: string[];
  files: string[];
  source: string;
  trust: string;
  supersedes: string | null;
  supersedes_target: SupersedesTarget | null;
  trust_transition: string;
  duplicate_record_id: string | null;
  planned_changes: string[];
  preview_digest: string;
  approval_token: string;
  approval_expires_in_secs: number;
  writes: boolean;
}

export interface MemorySaveResult {
  status: string;
  record_id: string;
  dedup: boolean;
  scope: string;
  project_id: string | null;
  home: string;
  home_source: string;
  source: string;
  trust: string;
  superseded_id: string | null;
  writes: boolean;
}

export interface CheckpointSaveInput {
  project_path: string;
  phase: string;
  task: string;
  completed: string[];
  incomplete: string[];
  next_action: string;
  blockers: string[];
  files: string[];
  test_results: string[];
  test_commands: string[];
  pending: string[];
  approved: string[];
  architecture: string[];
  bugs: string[];
}

export interface CheckpointSavePreview {
  project_path: string;
  project_id: string;
  home: string;
  home_source: string;
  phase: string;
  current_task: string;
  completed: string[];
  incomplete: string[];
  pending_decisions: string[];
  approved_decisions: string[];
  blockers: string[];
  architecture_decisions: string[];
  known_bugs: string[];
  test_commands: string[];
  test_results: string[];
  next_action: string;
  agent_source: string;
  files: string[];
  relevant_files: Array<{ path: string; present?: boolean }>;
  git: { branch?: string; commit?: string; status?: string };
  previous_checkpoint_id: string | null;
  tests_executed: boolean;
  mechanical_preserved_note: string;
  planned_changes: string[];
  preview_digest: string;
  approval_token: string;
  approval_expires_in_secs: number;
  writes: boolean;
}

export interface CheckpointSaveResult {
  status: string;
  checkpoint_id: string;
  project_id: string;
  project_path: string;
  home: string;
  home_source: string;
  phase: string;
  current_task: string;
  created_at: string;
  tests_executed: boolean;
  writes: boolean;
}

export interface CheckpointDetailResult {
  project_path: string;
  project_id: string;
  is_current: boolean;
  checkpoint: {
    checkpoint_id?: string;
    created_at?: string;
    phase?: string;
    current_task?: string;
    next_action?: string;
    agent_source?: string;
    completed?: string[];
    incomplete?: string[];
    blockers?: string[];
    pending_decisions?: string[];
    architecture_decisions?: string[];
    known_bugs?: string[];
    test_results?: Array<{ command?: string; result?: string } | string>;
    relevant_files?: Array<{ path: string; present?: boolean }>;
    git?: { branch?: string; commit?: string; status?: string };
  };
  writes: boolean;
}

export interface WorkerError {
  code: string;
  message: string;
  actionable_hint: string;
  diagnostics: string[];
}
