//! Explicitly typed Tauri IPC commands for Phase 11.5.1.
//!
//! No generic RPC forwarding, no shell execution, no arbitrary CLI pass-through,
//! and no arbitrary filesystem writes are exposed. Mutating actions require a
//! two-phase preview and a Rust-owned, short-lived, single-use approval token.

use crate::approval::ApprovalManager;
use crate::worker::{WorkerError, WorkerSupervisor, DEFAULT_TIMEOUT};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::Path;
use std::process::Command;
use std::sync::mpsc;
use tauri::{AppHandle, State};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineVersionPayload {
    engine_version: String,
    #[allow(dead_code)]
    protocol_version: String,
    #[allow(dead_code)]
    supported_protocols: Vec<String>,
    python_version: String,
    sqlite_version: String,
    platform: String,
    mode: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineCapabilitiesPayload {
    protocol_version: String,
    #[allow(dead_code)]
    supported_protocols: Vec<String>,
    transport: String,
    #[allow(dead_code)]
    max_request_bytes: u64,
    #[allow(dead_code)]
    max_response_bytes: u64,
    methods: Vec<String>,
    #[allow(dead_code)]
    mode: String,
    offline_only: bool,
    writes: bool,
    online_discovery: bool,
    skill_install: bool,
    agent_config_writes: bool,
    listening_network_ports: bool,
    telemetry: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineHealthPayload {
    status: String,
    fts5: bool,
    fts5vocab: bool,
    #[allow(dead_code)]
    sqlite_version: String,
    #[allow(dead_code)]
    python_version: String,
    #[allow(dead_code)]
    home: String,
    home_source: String,
    home_exists: bool,
    #[allow(dead_code)]
    mode: String,
    #[allow(dead_code)]
    writes: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionFileStatus {
    pub filename: String,
    pub state: String,
    pub status: String,
    pub needs_repair: bool,
    pub has_user_content: bool,
    pub user_content_excerpt: String,
    pub backup_available: bool,
    pub shared_readers: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AgentHookStatus {
    pub agent: String,
    pub supported: bool,
    pub mode: String,
    pub status: String,
    pub path: Option<String>,
    pub events: Vec<String>,
    pub rollback_available: bool,
    pub error: String,
    pub live_verified_note: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct AgentsStatusPayload {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: Option<String>,
    project_id: Option<String>,
    agents: Vec<HashMap<String, String>>,
    fields: HashMap<String, Value>,
    #[serde(default)]
    instruction_files: Vec<InstructionFileStatus>,
    #[serde(default)]
    hook_statuses: Vec<AgentHookStatus>,
    #[serde(default)]
    launcher_state: String,
    #[allow(dead_code)]
    text: String,
    executed: bool,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct DetectedAgent {
    pub id: String,
    pub support: String,
    pub binary: Option<String>,
    pub app: Option<String>,
    pub bundle: Option<String>,
    pub version: Option<String>,
    pub reads: String,
    pub hooks_support: String,
    pub skills_dir: Option<String>,
    pub mcp_support: String,
    pub detected: bool,
    pub executed: bool,
}

#[derive(Debug, Serialize)]
pub struct DesktopSnapshot {
    pub engine_version: String,
    pub protocol_version: String,
    pub mode: String,
    pub status: String,
    pub python_version: String,
    pub sqlite_version: String,
    pub fts5: bool,
    pub fts5vocab: bool,
    pub os_platform: String,
    pub arch: String,
    pub runtime_source: String,
    pub transport: String,
    pub offline_only: bool,
    pub listening_network_ports: bool,
    pub telemetry: bool,
    pub writes_enabled: bool,
    pub allowlisted_methods: Vec<String>,
    pub memory_home_source: String,
    pub memory_home_exists: bool,
    pub agents_executed: bool,
    pub agents_writes: bool,
    pub agents: Vec<DetectedAgent>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProjectSummary {
    pub project_id: String,
    pub name: String,
    pub primary_path: String,
    pub paths: Vec<String>,
    pub origin: Option<String>,
    pub created: String,
    pub exists: bool,
    pub confirmed_memories: u64,
    pub observed_memories: u64,
    pub checkpoint_status: String,
    pub checkpoint_phase: String,
    pub checkpoint_task: String,
    pub checkpoint_updated: String,
    pub agents_md: String,
    pub claude_md: String,
    #[serde(default)]
    pub gemini_md: String,
    pub integration: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProjectsListResult {
    pub home_source: String,
    pub home_exists: bool,
    pub projects: Vec<ProjectSummary>,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawProjectsList {
    #[allow(dead_code)]
    home: String,
    home_source: String,
    home_exists: bool,
    projects: Vec<ProjectSummary>,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct ProjectAgentsResult {
    pub project_path: Option<String>,
    pub project_id: Option<String>,
    pub integration: String,
    pub agents_md: String,
    pub claude_md: String,
    pub gemini_md: String,
    pub hooks: String,
    pub launcher_state: String,
    pub instruction_files: Vec<InstructionFileStatus>,
    pub hook_statuses: Vec<AgentHookStatus>,
    pub executed: bool,
    pub writes: bool,
    pub agents: Vec<DetectedAgent>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryRecordItem {
    pub id: String,
    #[serde(rename = "type")]
    pub record_type: String,
    pub scope: String,
    pub title: String,
    pub created: String,
    pub updated: String,
    pub source: String,
    pub trust: String,
    pub tags: Vec<String>,
    pub files: Vec<String>,
    #[serde(default)]
    pub supersedes: Vec<String>,
    #[serde(default)]
    pub valid_to: Option<String>,
    pub body: String,
    pub untrusted: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemoryCounts {
    pub confirmed: u64,
    pub observed: u64,
    pub global: u64,
    pub superseded: u64,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawMemoryList {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_id: Option<String>,
    records: Vec<MemoryRecordItem>,
    #[serde(default)]
    superseded_records: Vec<MemoryRecordItem>,
    counts: MemoryCounts,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct MemoryListResult {
    pub project_id: Option<String>,
    pub records: Vec<MemoryRecordItem>,
    pub superseded_records: Vec<MemoryRecordItem>,
    pub counts: MemoryCounts,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawMemoryRecall {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_id: Option<String>,
    scope: String,
    records: u64,
    chars: u64,
    budget_chars: u64,
    budget_exceeded: bool,
    latency_ms: f64,
    #[allow(dead_code)]
    token_estimate: u64,
    #[allow(dead_code)]
    sqlite_bytes: u64,
    included_ids: Vec<String>,
    verified_files: Vec<String>,
    stale_refs: Vec<String>,
    #[allow(dead_code)]
    unverified_claims: Vec<String>,
    text: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct MemoryRecallResult {
    pub project_id: Option<String>,
    pub scope: String,
    pub records: u64,
    pub chars: u64,
    pub budget_chars: u64,
    pub budget_exceeded: bool,
    pub latency_ms: f64,
    pub included_ids: Vec<String>,
    pub verified_files: Vec<String>,
    pub stale_refs: Vec<String>,
    pub text: String,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawCheckpointList {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    history: Value,
    latest: Value,
    writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawCheckpointResume {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    #[allow(dead_code)]
    project_path: String,
    resume: Value,
    text: String,
    #[allow(dead_code)]
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct CheckpointsBundleResult {
    pub project_path: String,
    pub history: Value,
    pub latest: Value,
    pub resume: Value,
    pub resume_text: String,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawOfflineDiscovery {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    online: bool,
    report: Value,
    text: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct OfflineDiscoveryResult {
    pub project_path: String,
    pub online: bool,
    pub report: Value,
    pub text: String,
    pub writes: bool,
}

#[derive(Debug, Serialize)]
pub struct LaunchPreviewOptions {
    pub view: Option<String>,
    pub theme: Option<String>,
    pub lang: Option<String>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DuplicateProjectCandidate {
    pub project_id: String,
    pub name: String,
    pub paths: Vec<String>,
    pub origin: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawEnrollmentPreview {
    project_path: String,
    folder_name: String,
    project_id: String,
    home: String,
    home_source: String,
    home_exists: bool,
    custom_home: Option<String>,
    is_git_repo: bool,
    origin: Option<String>,
    status: String,
    recommended_action: String,
    can_apply: bool,
    blocking_reason: String,
    requires_share_confirmation: bool,
    existing_project_id: Option<String>,
    share_with: Option<String>,
    duplicates: Vec<DuplicateProjectCandidate>,
    planned_creates: Vec<String>,
    will_modify_agents: bool,
    will_install_skills: bool,
    will_configure_mcp: bool,
    will_enable_hooks: bool,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct ProjectEnrollmentPreview {
    pub project_path: String,
    pub folder_name: String,
    pub project_id: String,
    pub home: String,
    pub home_source: String,
    pub home_exists: bool,
    pub custom_home: Option<String>,
    pub is_git_repo: bool,
    pub origin: Option<String>,
    pub status: String,
    pub recommended_action: String,
    pub can_apply: bool,
    pub blocking_reason: String,
    pub requires_share_confirmation: bool,
    pub existing_project_id: Option<String>,
    pub share_with: Option<String>,
    pub duplicates: Vec<DuplicateProjectCandidate>,
    pub planned_creates: Vec<String>,
    pub will_modify_agents: bool,
    pub will_install_skills: bool,
    pub will_configure_mcp: bool,
    pub will_enable_hooks: bool,
    pub preview_digest: String,
    pub approval_token: Option<String>,
    pub approval_expires_in_secs: Option<u64>,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProjectEnrollmentResult {
    pub status: String,
    pub project_id: String,
    pub project_path: String,
    pub folder_name: String,
    pub home: String,
    pub home_source: String,
    pub shared: bool,
    pub created_files: Vec<String>,
    pub writes: bool,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemorySaveInput {
    pub scope: String,
    pub project_path: Option<String>,
    #[serde(rename = "type")]
    pub record_type: String,
    pub title: String,
    pub body: String,
    #[serde(default)]
    pub tags: Vec<String>,
    #[serde(default)]
    pub files: Vec<String>,
    pub supersedes: Option<String>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SupersedesTarget {
    pub id: String,
    pub title: String,
    #[serde(rename = "type")]
    pub record_type: String,
    pub source: String,
    pub trust: String,
    pub updated: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawMemorySavePreview {
    scope: String,
    project_path: Option<String>,
    project_id: Option<String>,
    home: String,
    home_source: String,
    #[serde(rename = "type")]
    record_type: String,
    title: String,
    body: String,
    tags: Vec<String>,
    files: Vec<String>,
    source: String,
    trust: String,
    supersedes: Option<String>,
    supersedes_target: Option<SupersedesTarget>,
    trust_transition: String,
    duplicate_record_id: Option<String>,
    planned_changes: Vec<String>,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct MemorySavePreview {
    pub scope: String,
    pub project_path: Option<String>,
    pub project_id: Option<String>,
    pub home: String,
    pub home_source: String,
    #[serde(rename = "type")]
    pub record_type: String,
    pub title: String,
    pub body: String,
    pub tags: Vec<String>,
    pub files: Vec<String>,
    pub source: String,
    pub trust: String,
    pub supersedes: Option<String>,
    pub supersedes_target: Option<SupersedesTarget>,
    pub trust_transition: String,
    pub duplicate_record_id: Option<String>,
    pub planned_changes: Vec<String>,
    pub preview_digest: String,
    pub approval_token: String,
    pub approval_expires_in_secs: u64,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MemorySaveResult {
    pub status: String,
    pub record_id: String,
    pub dedup: bool,
    pub scope: String,
    pub project_id: Option<String>,
    pub home: String,
    pub home_source: String,
    pub source: String,
    pub trust: String,
    pub superseded_id: Option<String>,
    pub writes: bool,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckpointSaveInput {
    pub project_path: String,
    #[serde(default)]
    pub phase: String,
    pub task: String,
    #[serde(default)]
    pub completed: Vec<String>,
    #[serde(default)]
    pub incomplete: Vec<String>,
    #[serde(default)]
    pub next_action: String,
    #[serde(default)]
    pub blockers: Vec<String>,
    #[serde(default)]
    pub files: Vec<String>,
    #[serde(default)]
    pub test_results: Vec<String>,
    #[serde(default)]
    pub test_commands: Vec<String>,
    #[serde(default)]
    pub pending: Vec<String>,
    #[serde(default)]
    pub approved: Vec<String>,
    #[serde(default)]
    pub architecture: Vec<String>,
    #[serde(default)]
    pub bugs: Vec<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawCheckpointSavePreview {
    project_path: String,
    project_id: String,
    home: String,
    home_source: String,
    phase: String,
    current_task: String,
    completed: Vec<String>,
    incomplete: Vec<String>,
    pending_decisions: Vec<String>,
    approved_decisions: Vec<String>,
    blockers: Vec<String>,
    architecture_decisions: Vec<String>,
    known_bugs: Vec<String>,
    test_commands: Vec<String>,
    test_results: Vec<String>,
    next_action: String,
    agent_source: String,
    files: Vec<String>,
    relevant_files: Value,
    git: Value,
    previous_checkpoint_id: Option<String>,
    tests_executed: bool,
    mechanical_preserved_note: String,
    planned_changes: Vec<String>,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct CheckpointSavePreview {
    pub project_path: String,
    pub project_id: String,
    pub home: String,
    pub home_source: String,
    pub phase: String,
    pub current_task: String,
    pub completed: Vec<String>,
    pub incomplete: Vec<String>,
    pub pending_decisions: Vec<String>,
    pub approved_decisions: Vec<String>,
    pub blockers: Vec<String>,
    pub architecture_decisions: Vec<String>,
    pub known_bugs: Vec<String>,
    pub test_commands: Vec<String>,
    pub test_results: Vec<String>,
    pub next_action: String,
    pub agent_source: String,
    pub files: Vec<String>,
    pub relevant_files: Value,
    pub git: Value,
    pub previous_checkpoint_id: Option<String>,
    pub tests_executed: bool,
    pub mechanical_preserved_note: String,
    pub planned_changes: Vec<String>,
    pub preview_digest: String,
    pub approval_token: String,
    pub approval_expires_in_secs: u64,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckpointSaveResult {
    pub status: String,
    pub checkpoint_id: String,
    pub project_id: String,
    pub project_path: String,
    pub home: String,
    pub home_source: String,
    pub phase: String,
    pub current_task: String,
    pub created_at: String,
    pub tests_executed: bool,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CheckpointDetailResult {
    pub project_path: String,
    pub project_id: String,
    pub is_current: bool,
    pub checkpoint: Value,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawCheckpointDetail {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    is_current: bool,
    checkpoint: Value,
    writes: bool,
}

fn validate_project_path(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed.len() > 4096 || trimmed.contains('\0') {
        return Err(WorkerError::new(
            "INVALID_PATH",
            "Project path is invalid.",
            "Select a registered project.",
            vec![],
        ));
    }
    let path = Path::new(trimmed);
    if !path.is_absolute() || path.components().any(|c| matches!(c, std::path::Component::ParentDir)) {
        return Err(WorkerError::new(
            "INVALID_PATH",
            "Project path must be an absolute path without traversal segments.",
            "Select a registered project.",
            vec![],
        ));
    }
    Ok(trimmed.to_string())
}

fn parse_agents(rows: Vec<HashMap<String, String>>) -> Vec<DetectedAgent> {
    rows.into_iter()
        .map(|entry| {
            let id = entry.get("id").cloned().unwrap_or_else(|| "unknown".into());
            let support = entry
                .get("support")
                .cloned()
                .unwrap_or_else(|| "unsupported".into());
            let binary = entry
                .get("binary")
                .filter(|v| v.as_str() != "absent")
                .cloned();
            let app = entry
                .get("app")
                .filter(|v| v.as_str() != "absent")
                .cloned();
            let bundle = entry.get("bundle").cloned();
            let version = entry.get("version").cloned();
            let reads = entry
                .get("reads")
                .cloned()
                .unwrap_or_else(|| "none".into());
            let hooks_support = entry
                .get("hooks")
                .cloned()
                .unwrap_or_else(|| "manual".into());
            let skills_dir = entry
                .get("skills")
                .filter(|v| v.as_str() != "none")
                .cloned();
            let mcp_support = entry
                .get("mcp")
                .cloned()
                .unwrap_or_else(|| "unsupported".into());
            let detected = binary.is_some() || app.is_some();
            let executed = entry.get("executed").map(|v| v == "yes").unwrap_or(false);
            DetectedAgent {
                id,
                support,
                binary,
                app,
                bundle,
                version,
                reads,
                hooks_support,
                skills_dir,
                mcp_support,
                detected,
                executed,
            }
        })
        .collect()
}

fn field_str(fields: &HashMap<String, Value>, key: &str, default: &str) -> String {
    fields
        .get(key)
        .and_then(|v| v.as_str())
        .unwrap_or(default)
        .to_string()
}

fn collect_snapshot(supervisor: &WorkerSupervisor) -> Result<DesktopSnapshot, WorkerError> {
    let version: EngineVersionPayload =
        supervisor.call_typed("system.version", json!({}), DEFAULT_TIMEOUT)?;
    let capabilities: EngineCapabilitiesPayload =
        supervisor.call_typed("system.capabilities", json!({}), DEFAULT_TIMEOUT)?;
    let health: EngineHealthPayload =
        supervisor.call_typed("system.health", json!({}), DEFAULT_TIMEOUT)?;
    let agents_raw: AgentsStatusPayload =
        supervisor.call_typed("agents.status", json!({}), DEFAULT_TIMEOUT)?;

    Ok(DesktopSnapshot {
        engine_version: version.engine_version,
        protocol_version: capabilities.protocol_version,
        mode: version.mode,
        status: health.status,
        python_version: version.python_version,
        sqlite_version: version.sqlite_version,
        fts5: health.fts5,
        fts5vocab: health.fts5vocab,
        os_platform: format!("{} ({})", std::env::consts::OS, version.platform),
        arch: std::env::consts::ARCH.to_string(),
        runtime_source: supervisor.runtime_source(),
        transport: capabilities.transport,
        offline_only: capabilities.offline_only,
        listening_network_ports: capabilities.listening_network_ports,
        telemetry: capabilities.telemetry,
        writes_enabled: capabilities.writes
            || capabilities.online_discovery
            || capabilities.skill_install
            || capabilities.agent_config_writes,
        allowlisted_methods: capabilities.methods,
        memory_home_source: health.home_source,
        memory_home_exists: health.home_exists,
        agents_executed: agents_raw.executed,
        agents_writes: agents_raw.writes,
        agents: parse_agents(agents_raw.agents),
    })
}

#[tauri::command]
pub fn get_desktop_snapshot(
    supervisor: State<'_, WorkerSupervisor>,
) -> Result<DesktopSnapshot, WorkerError> {
    collect_snapshot(&supervisor)
}

#[tauri::command]
pub fn restart_engine(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
) -> Result<DesktopSnapshot, WorkerError> {
    let _guard = approvals.mutation_guard()?;
    approvals.clear_all();
    supervisor.restart()?;
    collect_snapshot(&supervisor)
}

#[tauri::command]
pub fn cancel_online_operation(supervisor: State<'_, WorkerSupervisor>) -> bool {
    supervisor.cancel_active_online()
}

#[tauri::command]
pub fn list_projects(
    supervisor: State<'_, WorkerSupervisor>,
) -> Result<ProjectsListResult, WorkerError> {
    let raw: RawProjectsList = supervisor.call_typed("projects.list", json!({}), DEFAULT_TIMEOUT)?;
    Ok(ProjectsListResult {
        home_source: raw.home_source,
        home_exists: raw.home_exists,
        projects: raw.projects,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn get_project_agents(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: Option<String>,
) -> Result<ProjectAgentsResult, WorkerError> {
    let params = match project_path {
        Some(raw) => json!({ "project_path": validate_project_path(&raw)? }),
        None => json!({}),
    };
    let raw: AgentsStatusPayload = supervisor.call_typed("agents.status", params, DEFAULT_TIMEOUT)?;
    let launcher_state = if !raw.launcher_state.is_empty() {
        raw.launcher_state
    } else {
        field_str(&raw.fields, "launcher_state", "unknown")
    };
    Ok(ProjectAgentsResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        integration: field_str(&raw.fields, "integration", "not-applied"),
        agents_md: field_str(&raw.fields, "AGENTS.md", "not rendered"),
        claude_md: field_str(&raw.fields, "CLAUDE.md", "not rendered"),
        gemini_md: field_str(&raw.fields, "GEMINI.md", "not rendered"),
        hooks: field_str(&raw.fields, "hooks", "not installed"),
        launcher_state,
        instruction_files: raw.instruction_files,
        hook_statuses: raw.hook_statuses,
        executed: raw.executed,
        writes: raw.writes,
        agents: parse_agents(raw.agents),
    })
}

#[tauri::command]
pub fn list_memories(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: Option<String>,
    include_global: bool,
    include_observed: bool,
    include_superseded: Option<bool>,
) -> Result<MemoryListResult, WorkerError> {
    let mut params = serde_json::Map::new();
    if let Some(raw) = project_path {
        params.insert("project_path".into(), Value::String(validate_project_path(&raw)?));
    }
    params.insert("include_global".into(), Value::Bool(include_global));
    params.insert("include_observed".into(), Value::Bool(include_observed));
    params.insert("include_superseded".into(), Value::Bool(include_superseded.unwrap_or(true)));
    params.insert("limit".into(), Value::Number(100.into()));

    let raw: RawMemoryList =
        supervisor.call_typed("memory.list", Value::Object(params), DEFAULT_TIMEOUT)?;
    Ok(MemoryListResult {
        project_id: raw.project_id,
        records: raw.records,
        superseded_records: raw.superseded_records,
        counts: raw.counts,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn recall_memories(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: Option<String>,
    query: String,
    include_global: bool,
    include_observed: bool,
) -> Result<MemoryRecallResult, WorkerError> {
    let trimmed = query.trim();
    if trimmed.is_empty() || trimmed.len() > 500 {
        return Err(WorkerError::new(
            "INVALID_QUERY",
            "Search query must be between 1 and 500 characters.",
            "Enter a concise search query.",
            vec![],
        ));
    }
    let mut params = serde_json::Map::new();
    params.insert("query".into(), Value::String(trimmed.to_string()));
    if let Some(raw) = project_path {
        params.insert("project_path".into(), Value::String(validate_project_path(&raw)?));
        params.insert("include_global".into(), Value::Bool(include_global));
    } else {
        params.insert("global_only".into(), Value::Bool(true));
    }
    params.insert("include_observed".into(), Value::Bool(include_observed));

    let raw: RawMemoryRecall =
        supervisor.call_typed("memory.recall", Value::Object(params), DEFAULT_TIMEOUT)?;
    Ok(MemoryRecallResult {
        project_id: raw.project_id,
        scope: raw.scope,
        records: raw.records,
        chars: raw.chars,
        budget_chars: raw.budget_chars,
        budget_exceeded: raw.budget_exceeded,
        latency_ms: raw.latency_ms,
        included_ids: raw.included_ids,
        verified_files: raw.verified_files,
        stale_refs: raw.stale_refs,
        text: raw.text,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn get_checkpoints(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
    include_observed: bool,
    recipient: Option<String>,
) -> Result<CheckpointsBundleResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_recipient = match recipient {
        Some(raw) if !raw.trim().is_empty() => {
            let clean = raw.trim();
            if !matches!(clean, "codex" | "codex-desktop" | "claude" | "grok" | "gemini" | "antigravity") {
                return Err(WorkerError::new(
                    "INVALID_RECIPIENT",
                    "Unsupported target agent for handoff.",
                    "Choose a supported coding agent or All hosts.",
                    vec![],
                ));
            }
            Some(clean.to_string())
        }
        _ => None,
    };

    let list_res: RawCheckpointList = supervisor.call_typed(
        "checkpoint.list",
        json!({ "project_path": valid_path }),
        DEFAULT_TIMEOUT,
    )?;
    let mut resume_params = serde_json::Map::new();
    resume_params.insert("project_path".into(), Value::String(valid_path));
    resume_params.insert("include_observed".into(), Value::Bool(include_observed));
    if let Some(host) = valid_recipient {
        resume_params.insert("recipient".into(), Value::String(host));
    }
    let resume_res: RawCheckpointResume = supervisor.call_typed(
        "checkpoint.resume",
        Value::Object(resume_params),
        DEFAULT_TIMEOUT,
    )?;
    Ok(CheckpointsBundleResult {
        project_path: list_res.project_path,
        history: list_res.history,
        latest: list_res.latest,
        resume: resume_res.resume,
        resume_text: resume_res.text,
        writes: list_res.writes,
    })
}

#[tauri::command]
pub fn run_offline_discovery(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
    task: String,
    categories: Vec<String>,
    profile: Option<String>,
) -> Result<OfflineDiscoveryResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let trimmed = task.trim();
    if trimmed.is_empty() || trimmed.len() > 2000 {
        return Err(WorkerError::new(
            "INVALID_TASK",
            "Discovery task must be between 1 and 2,000 characters.",
            "Describe what you are working on to run offline workspace discovery.",
            vec![],
        ));
    }
    let clean_profile = validate_discovery_profile(profile.as_deref())?;
    for cat in &categories {
        if !matches!(cat.as_str(), "skills" | "mcp" | "repos") {
            return Err(WorkerError::new(
                "INVALID_CATEGORY",
                "Unsupported discovery category.",
                "Choose Skills, MCP, or Repositories.",
                vec![],
            ));
        }
    }
    let raw: RawOfflineDiscovery = supervisor.call_typed(
        "discover.offline",
        json!({
            "project_path": valid_path,
            "task": trimmed,
            "categories": categories,
            "profile": clean_profile,
        }),
        DEFAULT_TIMEOUT,
    )?;
    Ok(OfflineDiscoveryResult {
        project_path: raw.project_path,
        online: raw.online,
        report: raw.report,
        text: raw.text,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn get_launch_preview_options() -> LaunchPreviewOptions {
    let view = std::env::var("OWLOG_DESKTOP_PREVIEW_VIEW")
        .ok()
        .filter(|v| matches!(v.as_str(), "projects" | "memory" | "checkpoints" | "agents" | "discover" | "settings"));
    let theme = std::env::var("OWLOG_DESKTOP_PREVIEW_THEME")
        .ok()
        .filter(|v| matches!(v.as_str(), "system" | "light" | "dark"));
    let lang = std::env::var("OWLOG_DESKTOP_PREVIEW_LANG")
        .ok()
        .filter(|v| matches!(v.as_str(), "en" | "tr"));
    LaunchPreviewOptions { view, theme, lang }
}

fn validate_share_with(raw: Option<String>) -> Result<Option<String>, WorkerError> {
    let Some(val) = raw else {
        return Ok(None);
    };
    let trimmed = val.trim();
    if trimmed.is_empty() {
        return Ok(None);
    }
    if trimmed.len() > 64 || !trimmed.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_') {
        return Err(WorkerError::new(
            "INVALID_PROJECT_ID",
            "Selected project identifier is invalid.",
            "Choose an existing project from the preview list.",
            vec![],
        ));
    }
    Ok(Some(trimmed.to_string()))
}

fn folder_picker_title(locale: Option<&str>) -> &'static str {
    match locale.map(str::trim) {
        Some("tr") => "Proje klasörü seçin",
        _ => "Choose a project folder",
    }
}

#[tauri::command]
pub fn pick_project_folder(
    app: AppHandle,
    locale: Option<String>,
) -> Result<Option<String>, WorkerError> {
    let title = folder_picker_title(locale.as_deref());
    let (tx, rx) = mpsc::channel();
    app.run_on_main_thread(move || {
        let picked = rfd::FileDialog::new()
            .set_title(title)
            .pick_folder()
            .map(|p| p.to_string_lossy().to_string());
        let _ = tx.send(picked);
    })
    .map_err(|err| {
        WorkerError::new(
            "FOLDER_PICKER_ERROR",
            format!("Unable to open the system folder picker: {err}"),
            "Try again from the Projects screen.",
            vec![],
        )
    })?;

    rx.recv().map_err(|_| {
        WorkerError::new(
            "FOLDER_PICKER_CANCELLED",
            "Folder selection was interrupted.",
            "Try clicking Add Project again.",
            vec![],
        )
    })
}

#[tauri::command]
pub fn preview_project_enrollment(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    share_with: Option<String>,
) -> Result<ProjectEnrollmentPreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_share = validate_share_with(share_with)?;

    let mut params = serde_json::Map::new();
    params.insert("project_path".into(), Value::String(valid_path));
    if let Some(ref sid) = valid_share {
        params.insert("share_with".into(), Value::String(sid.clone()));
    }

    let raw: RawEnrollmentPreview = supervisor.call_typed(
        "project.enroll.preview",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )?;

    let (approval_token, approval_expires_in_secs) = if raw.can_apply {
        let params_digest = ApprovalManager::enrollment_params_digest(raw.share_with.as_deref());
        let (tok, ttl) = approvals.issue(
            "project.enroll.apply",
            &raw.project_path,
            &raw.project_id,
            &params_digest,
            &raw.preview_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(ProjectEnrollmentPreview {
        project_path: raw.project_path,
        folder_name: raw.folder_name,
        project_id: raw.project_id,
        home: raw.home,
        home_source: raw.home_source,
        home_exists: raw.home_exists,
        custom_home: raw.custom_home,
        is_git_repo: raw.is_git_repo,
        origin: raw.origin,
        status: raw.status,
        recommended_action: raw.recommended_action,
        can_apply: raw.can_apply,
        blocking_reason: raw.blocking_reason,
        requires_share_confirmation: raw.requires_share_confirmation,
        existing_project_id: raw.existing_project_id,
        share_with: raw.share_with,
        duplicates: raw.duplicates,
        planned_creates: raw.planned_creates,
        will_modify_agents: raw.will_modify_agents,
        will_install_skills: raw.will_install_skills,
        will_configure_mcp: raw.will_configure_mcp,
        will_enable_hooks: raw.will_enable_hooks,
        preview_digest: raw.preview_digest,
        approval_token,
        approval_expires_in_secs,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn cancel_enrollment_preview(
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
) -> bool {
    approvals.cancel(&approval_token)
}

#[tauri::command]
pub fn confirm_project_enrollment(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    project_path: String,
    project_id: String,
    share_with: Option<String>,
    preview_digest: String,
) -> Result<ProjectEnrollmentResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_share = validate_share_with(share_with)?;
    let _guard = approvals.mutation_guard()?;

    let params_digest = ApprovalManager::enrollment_params_digest(valid_share.as_deref());
    approvals.consume(
        &approval_token,
        "project.enroll.apply",
        &valid_path,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    let mut params = serde_json::Map::new();
    params.insert("project_path".into(), Value::String(valid_path));
    params.insert(
        "expected_preview_digest".into(),
        Value::String(preview_digest.trim().to_string()),
    );
    if let Some(sid) = valid_share {
        params.insert("share_with".into(), Value::String(sid));
    }

    supervisor.call_typed(
        "project.enroll.apply",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )
}

#[tauri::command]
pub fn open_registered_project_folder(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
) -> Result<(), WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let candidate = Path::new(&valid_path);
    let meta = std::fs::symlink_metadata(candidate).map_err(|_| {
        WorkerError::new(
            "FOLDER_MISSING",
            "This project folder could not be found on disk.",
            "It may have been moved or renamed.",
            vec![],
        )
    })?;
    if meta.file_type().is_symlink() || !meta.is_dir() {
        return Err(WorkerError::new(
            "INVALID_FOLDER",
            "Refusing to open a symlink or non-directory path.",
            "Select a regular registered project folder.",
            vec![],
        ));
    }
    let canonical = std::fs::canonicalize(candidate).map_err(|_| {
        WorkerError::new(
            "FOLDER_UNREACHABLE",
            "Unable to resolve the project folder path.",
            "Check folder permissions and try again.",
            vec![],
        )
    })?;

    // Strictly verify the requested folder belongs to a registered Owlog project.
    let list: RawProjectsList = supervisor.call_typed("projects.list", json!({}), DEFAULT_TIMEOUT)?;
    let is_registered = list.projects.iter().any(|proj| {
        proj.paths.iter().any(|registered| {
            let reg_is_link = std::fs::symlink_metadata(registered)
                .map(|m| m.file_type().is_symlink())
                .unwrap_or(true);
            !reg_is_link
                && std::fs::canonicalize(registered)
                    .map(|p| p == canonical)
                    .unwrap_or(false)
        })
    });
    if !is_registered {
        return Err(WorkerError::new(
            "UNREGISTERED_FOLDER",
            "Only registered OwlogBrain project folders can be opened from this action.",
            "Add the project first.",
            vec![],
        ));
    }

    #[cfg(target_os = "macos")]
    let status = Command::new("/usr/bin/open")
        .arg("--")
        .arg(&canonical)
        .status();

    #[cfg(target_os = "windows")]
    let status = {
        let raw_win = canonical.to_string_lossy();
        let display = raw_win.strip_prefix(r"\\?\").unwrap_or(&raw_win);
        Command::new("explorer.exe").arg(display).status()
    };

    #[cfg(all(not(target_os = "macos"), not(target_os = "windows")))]
    let status = Command::new("xdg-open").arg(&canonical).status();

    match status {
        Ok(exit) if exit.success() => Ok(()),
        _ => Err(WorkerError::new(
            "OPEN_FOLDER_FAILED",
            "Unable to open this folder in your system file manager.",
            "Check that the folder still exists.",
            vec![],
        )),
    }
}

fn memory_save_rpc_params(input: &MemorySaveInput) -> Result<serde_json::Map<String, Value>, WorkerError> {
    let scope = input.scope.trim();
    if !matches!(scope, "project" | "global") {
        return Err(WorkerError::new(
            "INVALID_SCOPE",
            "Choose either Project or Global scope.",
            "Select where this note should be stored.",
            vec![],
        ));
    }
    let record_type = input.record_type.trim();
    if !matches!(record_type, "preference" | "decision" | "fact" | "checkpoint" | "question") {
        return Err(WorkerError::new(
            "INVALID_TYPE",
            "Unsupported note category.",
            "Choose Decision, Fact, Preference, Question, or Checkpoint.",
            vec![],
        ));
    }
    let mut params = serde_json::Map::new();
    params.insert("scope".into(), Value::String(scope.to_string()));
    if scope == "project" {
        let raw_path = input.project_path.as_deref().ok_or_else(|| {
            WorkerError::new(
                "MISSING_PROJECT",
                "Select a project before saving a project note.",
                "Choose a project or switch scope to Global.",
                vec![],
            )
        })?;
        params.insert("project_path".into(), Value::String(validate_project_path(raw_path)?));
    }
    params.insert("type".into(), Value::String(record_type.to_string()));
    params.insert("title".into(), Value::String(input.title.trim().to_string()));
    params.insert("body".into(), Value::String(input.body.clone()));
    params.insert(
        "tags".into(),
        Value::Array(
            input
                .tags
                .iter()
                .map(|s| s.trim())
                .filter(|s| !s.is_empty())
                .map(|s| Value::String(s.to_string()))
                .collect(),
        ),
    );
    params.insert(
        "files".into(),
        Value::Array(
            input
                .files
                .iter()
                .map(|s| s.trim())
                .filter(|s| !s.is_empty())
                .map(|s| Value::String(s.to_string()))
                .collect(),
        ),
    );
    if let Some(ref sup) = input.supersedes {
        let trimmed = sup.trim();
        if !trimmed.is_empty() {
            params.insert("supersedes".into(), Value::String(trimmed.to_string()));
        }
    }
    Ok(params)
}

#[tauri::command]
pub fn cancel_approval(
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
) -> bool {
    approvals.cancel(&approval_token)
}

#[tauri::command]
pub fn preview_memory_save(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    input: MemorySaveInput,
) -> Result<MemorySavePreview, WorkerError> {
    let params = memory_save_rpc_params(&input)?;
    let raw: RawMemorySavePreview = supervisor.call_typed(
        "memory.save.preview",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )?;

    let canonical_target = raw.project_path.as_deref().unwrap_or("global");
    let project_key = raw.project_id.as_deref().unwrap_or("global");
    let params_digest = ApprovalManager::params_digest(
        "memory.save.v1",
        &json!({
            "scope": raw.scope,
            "type": raw.record_type,
            "title": raw.title,
            "body": raw.body,
            "tags": raw.tags,
            "files": raw.files,
            "supersedes": raw.supersedes,
        }),
    );
    let (token, ttl) = approvals.issue(
        "memory.save.apply",
        canonical_target,
        project_key,
        &params_digest,
        &raw.preview_digest,
    )?;

    Ok(MemorySavePreview {
        scope: raw.scope,
        project_path: raw.project_path,
        project_id: raw.project_id,
        home: raw.home,
        home_source: raw.home_source,
        record_type: raw.record_type,
        title: raw.title,
        body: raw.body,
        tags: raw.tags,
        files: raw.files,
        source: raw.source,
        trust: raw.trust,
        supersedes: raw.supersedes,
        supersedes_target: raw.supersedes_target,
        trust_transition: raw.trust_transition,
        duplicate_record_id: raw.duplicate_record_id,
        planned_changes: raw.planned_changes,
        preview_digest: raw.preview_digest,
        approval_token: token,
        approval_expires_in_secs: ttl,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn confirm_memory_save(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    input: MemorySaveInput,
    project_id: Option<String>,
    preview_digest: String,
) -> Result<MemorySaveResult, WorkerError> {
    let mut params = memory_save_rpc_params(&input)?;
    let _guard = approvals.mutation_guard()?;

    let canonical_target = params
        .get("project_path")
        .and_then(|v| v.as_str())
        .unwrap_or("global");
    let project_key = project_id.as_deref().unwrap_or("global").trim();
    let params_digest = ApprovalManager::params_digest(
        "memory.save.v1",
        &json!({
            "scope": params.get("scope"),
            "type": params.get("type"),
            "title": params.get("title"),
            "body": params.get("body"),
            "tags": params.get("tags"),
            "files": params.get("files"),
            "supersedes": params.get("supersedes").cloned().unwrap_or(Value::Null),
        }),
    );

    approvals.consume(
        &approval_token,
        "memory.save.apply",
        canonical_target,
        project_key,
        &params_digest,
        preview_digest.trim(),
    )?;

    params.insert(
        "expected_preview_digest".into(),
        Value::String(preview_digest.trim().to_string()),
    );
    supervisor.call_typed(
        "memory.save.apply",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )
}

fn checkpoint_save_rpc_params(input: &CheckpointSaveInput) -> Result<serde_json::Map<String, Value>, WorkerError> {
    let valid_path = validate_project_path(&input.project_path)?;
    let clean_vec = |items: &[String]| -> Value {
        Value::Array(
            items
                .iter()
                .map(|s| s.trim())
                .filter(|s| !s.is_empty())
                .map(|s| Value::String(s.to_string()))
                .collect(),
        )
    };
    let mut params = serde_json::Map::new();
    params.insert("project_path".into(), Value::String(valid_path));
    params.insert("phase".into(), Value::String(input.phase.trim().to_string()));
    params.insert("task".into(), Value::String(input.task.trim().to_string()));
    params.insert("completed".into(), clean_vec(&input.completed));
    params.insert("incomplete".into(), clean_vec(&input.incomplete));
    params.insert("next_action".into(), Value::String(input.next_action.trim().to_string()));
    params.insert("blockers".into(), clean_vec(&input.blockers));
    params.insert("files".into(), clean_vec(&input.files));
    params.insert("test_results".into(), clean_vec(&input.test_results));
    params.insert("test_commands".into(), clean_vec(&input.test_commands));
    params.insert("pending".into(), clean_vec(&input.pending));
    params.insert("approved".into(), clean_vec(&input.approved));
    params.insert("architecture".into(), clean_vec(&input.architecture));
    params.insert("bugs".into(), clean_vec(&input.bugs));
    Ok(params)
}

#[tauri::command]
pub fn preview_checkpoint_save(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    input: CheckpointSaveInput,
) -> Result<CheckpointSavePreview, WorkerError> {
    let params = checkpoint_save_rpc_params(&input)?;
    let raw: RawCheckpointSavePreview = supervisor.call_typed(
        "checkpoint.save.preview",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )?;

    let params_digest = ApprovalManager::params_digest(
        "checkpoint.save.v1",
        &json!({
            "phase": raw.phase,
            "current_task": raw.current_task,
            "completed": raw.completed,
            "incomplete": raw.incomplete,
            "next_action": raw.next_action,
            "blockers": raw.blockers,
            "files": raw.files,
            "test_results": raw.test_results,
            "test_commands": raw.test_commands,
            "pending_decisions": raw.pending_decisions,
            "approved_decisions": raw.approved_decisions,
            "architecture_decisions": raw.architecture_decisions,
            "known_bugs": raw.known_bugs,
        }),
    );
    let (token, ttl) = approvals.issue(
        "checkpoint.save.apply",
        &raw.project_path,
        &raw.project_id,
        &params_digest,
        &raw.preview_digest,
    )?;

    Ok(CheckpointSavePreview {
        project_path: raw.project_path,
        project_id: raw.project_id,
        home: raw.home,
        home_source: raw.home_source,
        phase: raw.phase,
        current_task: raw.current_task,
        completed: raw.completed,
        incomplete: raw.incomplete,
        pending_decisions: raw.pending_decisions,
        approved_decisions: raw.approved_decisions,
        blockers: raw.blockers,
        architecture_decisions: raw.architecture_decisions,
        known_bugs: raw.known_bugs,
        test_commands: raw.test_commands,
        test_results: raw.test_results,
        next_action: raw.next_action,
        agent_source: raw.agent_source,
        files: raw.files,
        relevant_files: raw.relevant_files,
        git: raw.git,
        previous_checkpoint_id: raw.previous_checkpoint_id,
        tests_executed: raw.tests_executed,
        mechanical_preserved_note: raw.mechanical_preserved_note,
        planned_changes: raw.planned_changes,
        preview_digest: raw.preview_digest,
        approval_token: token,
        approval_expires_in_secs: ttl,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn confirm_checkpoint_save(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    input: CheckpointSaveInput,
    project_id: String,
    preview_digest: String,
) -> Result<CheckpointSaveResult, WorkerError> {
    let mut params = checkpoint_save_rpc_params(&input)?;
    let _guard = approvals.mutation_guard()?;

    let canonical_target = params
        .get("project_path")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();

    let norm_opt = |k: &str| -> String {
        let s = params.get(k).and_then(|v| v.as_str()).unwrap_or("").trim();
        if s.is_empty() { "unknown".to_string() } else { s.split_whitespace().collect::<Vec<_>>().join(" ") }
    };
    let norm_vec = |k: &str| -> Vec<String> {
        params
            .get(k)
            .and_then(|v| v.as_array())
            .map(|arr| {
                arr.iter()
                    .filter_map(|v| v.as_str())
                    .map(|s| s.split_whitespace().collect::<Vec<_>>().join(" "))
                    .filter(|s| !s.is_empty())
                    .collect()
            })
            .unwrap_or_default()
    };

    let params_digest = ApprovalManager::params_digest(
        "checkpoint.save.v1",
        &json!({
            "phase": norm_opt("phase"),
            "current_task": norm_opt("task"),
            "completed": norm_vec("completed"),
            "incomplete": norm_vec("incomplete"),
            "next_action": norm_opt("next_action"),
            "blockers": norm_vec("blockers"),
            "files": params.get("files").cloned().unwrap_or_else(|| json!([])),
            "test_results": params.get("test_results").cloned().unwrap_or_else(|| json!([])),
            "test_commands": norm_vec("test_commands"),
            "pending_decisions": norm_vec("pending"),
            "approved_decisions": norm_vec("approved"),
            "architecture_decisions": norm_vec("architecture"),
            "known_bugs": norm_vec("bugs"),
        }),
    );

    approvals.consume(
        &approval_token,
        "checkpoint.save.apply",
        &canonical_target,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    params.insert(
        "expected_preview_digest".into(),
        Value::String(preview_digest.trim().to_string()),
    );
    supervisor.call_typed(
        "checkpoint.save.apply",
        Value::Object(params),
        DEFAULT_TIMEOUT,
    )
}

#[tauri::command]
pub fn get_checkpoint_detail(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
    checkpoint_id: String,
) -> Result<CheckpointDetailResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let trimmed_id = checkpoint_id.trim();
    if trimmed_id.is_empty() || trimmed_id.len() > 64 || !trimmed_id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-') {
        return Err(WorkerError::new(
            "INVALID_CHECKPOINT_ID",
            "Checkpoint identifier is invalid.",
            "Choose a checkpoint from the history list.",
            vec![],
        ));
    }
    let raw: RawCheckpointDetail = supervisor.call_typed(
        "checkpoint.get",
        json!({ "project_path": valid_path, "checkpoint_id": trimmed_id }),
        DEFAULT_TIMEOUT,
    )?;
    Ok(CheckpointDetailResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        is_current: raw.is_current,
        checkpoint: raw.checkpoint,
        writes: raw.writes,
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AgentIntegrationFilePlan {
    pub filename: String,
    pub current_state: String,
    pub current_status: String,
    pub planned_action: String,
    pub has_user_content: bool,
    pub user_content_excerpt: String,
    pub backup_available: bool,
    pub shared_readers: Vec<String>,
    pub other_affected_hosts: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SharedInstructionImpact {
    pub is_shared: bool,
    pub affected_files: Vec<String>,
    pub affected_hosts: Vec<String>,
    pub other_hosts: Vec<String>,
    pub requires_shared_confirmation: bool,
    pub warning: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawAgentIntegrationPreview {
    project_path: String,
    project_id: String,
    home: String,
    home_source: String,
    agent: String,
    operation: String,
    merge: bool,
    launcher_state: String,
    managed_region_chars: u64,
    managed_region_preview: String,
    files: Vec<AgentIntegrationFilePlan>,
    shared_impact: SharedInstructionImpact,
    needs_merge_opt_in: bool,
    can_apply: bool,
    blocking_reason: String,
    enrollment_note: String,
    live_verified_note: String,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct AgentIntegrationPreview {
    pub project_path: String,
    pub project_id: String,
    pub home: String,
    pub home_source: String,
    pub agent: String,
    pub operation: String,
    pub merge: bool,
    pub launcher_state: String,
    pub managed_region_chars: u64,
    pub managed_region_preview: String,
    pub files: Vec<AgentIntegrationFilePlan>,
    pub shared_impact: SharedInstructionImpact,
    pub needs_merge_opt_in: bool,
    pub can_apply: bool,
    pub blocking_reason: String,
    pub enrollment_note: String,
    pub live_verified_note: String,
    pub preview_digest: String,
    pub approval_token: Option<String>,
    pub approval_expires_in_secs: Option<u64>,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AgentIntegrationOutcome {
    pub filename: String,
    pub outcome: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AgentIntegrationResult {
    pub status: String,
    pub agent: String,
    pub operation: String,
    pub project_id: String,
    pub project_path: String,
    pub home: String,
    pub home_source: String,
    pub results: Vec<AgentIntegrationOutcome>,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawHookChangePreview {
    project_path: String,
    project_id: String,
    home: String,
    home_source: String,
    agent: String,
    operation: String,
    supported: bool,
    status: String,
    planned_action: String,
    hook_file: Option<String>,
    events: Vec<String>,
    has_existing_config: bool,
    configuration_preview: String,
    can_apply: bool,
    blocking_reason: String,
    global_config_note: String,
    live_verified_note: String,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct HookChangePreview {
    pub project_path: String,
    pub project_id: String,
    pub home: String,
    pub home_source: String,
    pub agent: String,
    pub operation: String,
    pub supported: bool,
    pub status: String,
    pub planned_action: String,
    pub hook_file: Option<String>,
    pub events: Vec<String>,
    pub has_existing_config: bool,
    pub configuration_preview: String,
    pub can_apply: bool,
    pub blocking_reason: String,
    pub global_config_note: String,
    pub live_verified_note: String,
    pub preview_digest: String,
    pub approval_token: Option<String>,
    pub approval_expires_in_secs: Option<u64>,
    pub writes: bool,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HookChangeResult {
    pub status: String,
    pub agent: String,
    pub operation: String,
    pub project_id: String,
    pub project_path: String,
    pub home: String,
    pub home_source: String,
    pub hook_file: Option<String>,
    pub events: Vec<String>,
    pub writes: bool,
}

fn validate_integration_agent(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim();
    if matches!(
        trimmed,
        "antigravity" | "gemini" | "codex" | "codex-desktop" | "claude" | "grok"
    ) {
        return Ok(trimmed.to_string());
    }
    Err(WorkerError::new(
        "UNSUPPORTED_ASSISTANT",
        "This assistant does not support managed project instructions in OwlogBrain.",
        "Use manual handoff from Checkpoints for unsupported assistants.",
        vec![],
    ))
}

fn validate_integration_operation(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim();
    if matches!(trimmed, "connect" | "repair" | "disconnect" | "rollback") {
        return Ok(trimmed.to_string());
    }
    Err(WorkerError::new(
        "INVALID_OPERATION",
        "Unsupported assistant integration action.",
        "Choose Connect, Repair, Disconnect, or Roll back.",
        vec![],
    ))
}

fn validate_hook_operation(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim();
    if matches!(trimmed, "enable" | "disable") {
        return Ok(trimmed.to_string());
    }
    Err(WorkerError::new(
        "INVALID_OPERATION",
        "Unsupported automatic handoff hook action.",
        "Choose Enable or Disable.",
        vec![],
    ))
}

#[tauri::command]
pub fn preview_agent_integration(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    agent: String,
    operation: String,
    merge: bool,
) -> Result<AgentIntegrationPreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let valid_op = validate_integration_operation(&operation)?;

    let raw: RawAgentIntegrationPreview = supervisor.call_typed(
        "agents.integration.preview",
        json!({
            "project_path": valid_path,
            "agent": valid_agent,
            "operation": valid_op,
            "merge": merge,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let (approval_token, approval_expires_in_secs) = if raw.can_apply {
        let params_digest = ApprovalManager::params_digest(
            "agents.integration.v1",
            &json!({
                "agent": raw.agent,
                "operation": raw.operation,
                "merge": raw.merge,
            }),
        );
        let (tok, ttl) = approvals.issue(
            "agents.integration.apply",
            &raw.project_path,
            &raw.project_id,
            &params_digest,
            &raw.preview_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(AgentIntegrationPreview {
        project_path: raw.project_path,
        project_id: raw.project_id,
        home: raw.home,
        home_source: raw.home_source,
        agent: raw.agent,
        operation: raw.operation,
        merge: raw.merge,
        launcher_state: raw.launcher_state,
        managed_region_chars: raw.managed_region_chars,
        managed_region_preview: raw.managed_region_preview,
        files: raw.files,
        shared_impact: raw.shared_impact,
        needs_merge_opt_in: raw.needs_merge_opt_in,
        can_apply: raw.can_apply,
        blocking_reason: raw.blocking_reason,
        enrollment_note: raw.enrollment_note,
        live_verified_note: raw.live_verified_note,
        preview_digest: raw.preview_digest,
        approval_token,
        approval_expires_in_secs,
        writes: raw.writes,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn confirm_agent_integration(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    project_path: String,
    project_id: String,
    agent: String,
    operation: String,
    merge: bool,
    acknowledge_shared_impact: bool,
    preview_digest: String,
) -> Result<AgentIntegrationResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let valid_op = validate_integration_operation(&operation)?;
    let _guard = approvals.mutation_guard()?;

    let params_digest = ApprovalManager::params_digest(
        "agents.integration.v1",
        &json!({
            "agent": valid_agent,
            "operation": valid_op,
            "merge": merge,
        }),
    );

    approvals.consume(
        &approval_token,
        "agents.integration.apply",
        &valid_path,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    supervisor.call_typed(
        "agents.integration.apply",
        json!({
            "project_path": valid_path,
            "agent": valid_agent,
            "operation": valid_op,
            "merge": merge,
            "acknowledge_shared_impact": acknowledge_shared_impact,
            "expected_preview_digest": preview_digest.trim(),
        }),
        DEFAULT_TIMEOUT,
    )
}

#[tauri::command]
pub fn preview_hook_change(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    agent: String,
    operation: String,
) -> Result<HookChangePreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let valid_op = validate_hook_operation(&operation)?;

    let raw: RawHookChangePreview = supervisor.call_typed(
        "hooks.manage.preview",
        json!({
            "project_path": valid_path,
            "agent": valid_agent,
            "operation": valid_op,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let (approval_token, approval_expires_in_secs) = if raw.supported && raw.can_apply {
        let params_digest = ApprovalManager::params_digest(
            "hooks.manage.v1",
            &json!({
                "agent": raw.agent,
                "operation": raw.operation,
            }),
        );
        let (tok, ttl) = approvals.issue(
            "hooks.manage.apply",
            &raw.project_path,
            &raw.project_id,
            &params_digest,
            &raw.preview_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(HookChangePreview {
        project_path: raw.project_path,
        project_id: raw.project_id,
        home: raw.home,
        home_source: raw.home_source,
        agent: raw.agent,
        operation: raw.operation,
        supported: raw.supported,
        status: raw.status,
        planned_action: raw.planned_action,
        hook_file: raw.hook_file,
        events: raw.events,
        has_existing_config: raw.has_existing_config,
        configuration_preview: raw.configuration_preview,
        can_apply: raw.can_apply,
        blocking_reason: raw.blocking_reason,
        global_config_note: raw.global_config_note,
        live_verified_note: raw.live_verified_note,
        preview_digest: raw.preview_digest,
        approval_token,
        approval_expires_in_secs,
        writes: raw.writes,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn confirm_hook_change(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    project_path: String,
    project_id: String,
    agent: String,
    operation: String,
    preview_digest: String,
) -> Result<HookChangeResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let valid_op = validate_hook_operation(&operation)?;
    let _guard = approvals.mutation_guard()?;

    let params_digest = ApprovalManager::params_digest(
        "hooks.manage.v1",
        &json!({
            "agent": valid_agent,
            "operation": valid_op,
        }),
    );

    approvals.consume(
        &approval_token,
        "hooks.manage.apply",
        &valid_path,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    supervisor.call_typed(
        "hooks.manage.apply",
        json!({
            "project_path": valid_path,
            "agent": valid_agent,
            "operation": valid_op,
            "expected_preview_digest": preview_digest.trim(),
        }),
        DEFAULT_TIMEOUT,
    )
}

const ONLINE_DISCOVERY_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(40);

fn validate_discovery_profile(raw: Option<&str>) -> Result<String, WorkerError> {
    let profile = raw.unwrap_or("quick").trim();
    if matches!(profile, "quick" | "standard" | "deep") {
        return Ok(profile.to_string());
    }
    Err(WorkerError::new(
        "INVALID_PROFILE",
        "Unsupported discovery profile.",
        "Choose Quick, Standard, or Deep.",
        vec![],
    ))
}

fn validate_discovery_categories(categories: &[String]) -> Result<Vec<String>, WorkerError> {
    let mut cleaned = Vec::new();
    for cat in categories {
        let trimmed = cat.trim();
        if !matches!(trimmed, "skills" | "mcp" | "repos") {
            return Err(WorkerError::new(
                "INVALID_CATEGORY",
                "Unsupported discovery category.",
                "Choose Skills, MCP, or Repositories.",
                vec![],
            ));
        }
        if !cleaned.iter().any(|existing| existing == trimmed) {
            cleaned.push(trimmed.to_string());
        }
    }
    Ok(cleaned)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OutboundServiceNotice {
    pub host: String,
    pub category: String,
    pub purpose: String,
    pub transmitted_terms: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoveryBudgetInfo {
    pub requests: u64,
    pub response_bytes: u64,
    pub seconds: u64,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawOnlineDiscoveryPreview {
    project_path: String,
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    online_needed: bool,
    abstention_reason: String,
    task_class: String,
    profile: String,
    categories: Vec<String>,
    stack: Vec<String>,
    existing: Vec<String>,
    memory: Vec<String>,
    needs: Vec<String>,
    skipped: HashMap<String, String>,
    services: Vec<OutboundServiceNotice>,
    transmitted_terms: HashMap<String, Vec<String>>,
    reasons: Vec<String>,
    never_transmitted: Vec<String>,
    budget: DiscoveryBudgetInfo,
    plan_digest: String,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct OnlineDiscoveryPreview {
    pub project_path: String,
    pub online_needed: bool,
    pub abstention_reason: String,
    pub task_class: String,
    pub profile: String,
    pub categories: Vec<String>,
    pub stack: Vec<String>,
    pub existing: Vec<String>,
    pub memory: Vec<String>,
    pub needs: Vec<String>,
    pub skipped: HashMap<String, String>,
    pub services: Vec<OutboundServiceNotice>,
    pub transmitted_terms: HashMap<String, Vec<String>>,
    pub reasons: Vec<String>,
    pub never_transmitted: Vec<String>,
    pub budget: DiscoveryBudgetInfo,
    pub plan_digest: String,
    pub consent_token: Option<String>,
    pub consent_expires_in_secs: Option<u64>,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawOnlineDiscoveryResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    online: bool,
    rate_limited: bool,
    report: Value,
    text: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct OnlineDiscoveryResult {
    pub project_path: String,
    pub online: bool,
    pub rate_limited: bool,
    pub report: Value,
    pub text: String,
    pub writes: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct McpAgentOverview {
    pub agent: String,
    pub support: String,
    pub source: String,
    pub version_observed: String,
    pub project_path: String,
    pub global_path: String,
    pub project_servers: Vec<String>,
    pub global_servers: Vec<String>,
    pub notes: Vec<String>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct McpOverviewResult {
    pub project_path: String,
    pub agents: Vec<McpAgentOverview>,
    pub network: String,
    pub writes: bool,
    pub executed: bool,
    pub credentials_exposed: bool,
    pub security_note: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawMcpInspectPreview {
    project_path: String,
    identifier: String,
    agent: String,
    services: Vec<OutboundServiceNotice>,
    never_transmitted: Vec<String>,
    plan_digest: String,
    writes: bool,
    executed: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct McpInspectPreview {
    pub project_path: String,
    pub identifier: String,
    pub agent: String,
    pub services: Vec<OutboundServiceNotice>,
    pub never_transmitted: Vec<String>,
    pub plan_digest: String,
    pub consent_token: String,
    pub consent_expires_in_secs: u64,
    pub writes: bool,
    pub executed: bool,
    pub network: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct McpInspectResult {
    pub project_path: String,
    pub identifier: String,
    pub agent: String,
    pub found: bool,
    pub record: Option<Value>,
    pub diff: Value,
    pub errors: Vec<String>,
    pub rate_limited: bool,
    pub writes: bool,
    pub executed: bool,
    pub network: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawRepoInspectPreview {
    identifiers: Vec<String>,
    compare: bool,
    services: Vec<OutboundServiceNotice>,
    never_transmitted: Vec<String>,
    plan_digest: String,
    writes: bool,
    executed: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct RepoInspectPreview {
    pub identifiers: Vec<String>,
    pub compare: bool,
    pub services: Vec<OutboundServiceNotice>,
    pub never_transmitted: Vec<String>,
    pub plan_digest: String,
    pub consent_token: String,
    pub consent_expires_in_secs: u64,
    pub writes: bool,
    pub executed: bool,
    pub network: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RepoInspectResult {
    pub identifiers: Vec<String>,
    pub compare: bool,
    pub report: Value,
    pub text: String,
    pub rate_limited: bool,
    pub writes: bool,
    pub executed: bool,
    pub network: String,
}

#[tauri::command]
pub fn preview_online_discovery(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    task: String,
    categories: Vec<String>,
    profile: Option<String>,
) -> Result<OnlineDiscoveryPreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let trimmed = task.trim();
    if trimmed.is_empty() || trimmed.len() > 2000 {
        return Err(WorkerError::new(
            "INVALID_TASK",
            "Discovery task must be between 1 and 2,000 characters.",
            "Describe what you are working on before previewing online search.",
            vec![],
        ));
    }
    let clean_profile = validate_discovery_profile(profile.as_deref())?;
    let clean_cats = validate_discovery_categories(&categories)?;

    let raw: RawOnlineDiscoveryPreview = supervisor.call_typed(
        "discover.online.preview",
        json!({
            "project_path": valid_path,
            "task": trimmed,
            "categories": clean_cats,
            "profile": clean_profile,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let (consent_token, consent_expires_in_secs) = if raw.online_needed {
        let params_digest = ApprovalManager::params_digest(
            "discover.online.v1",
            &json!({
                "task": trimmed,
                "categories": clean_cats,
                "profile": raw.profile,
            }),
        );
        let (tok, ttl) = approvals.issue(
            "discover.online.execute",
            &raw.project_path,
            "online-discover",
            &params_digest,
            &raw.plan_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(OnlineDiscoveryPreview {
        project_path: raw.project_path,
        online_needed: raw.online_needed,
        abstention_reason: raw.abstention_reason,
        task_class: raw.task_class,
        profile: raw.profile,
        categories: raw.categories,
        stack: raw.stack,
        existing: raw.existing,
        memory: raw.memory,
        needs: raw.needs,
        skipped: raw.skipped,
        services: raw.services,
        transmitted_terms: raw.transmitted_terms,
        reasons: raw.reasons,
        never_transmitted: raw.never_transmitted,
        budget: raw.budget,
        plan_digest: raw.plan_digest,
        consent_token,
        consent_expires_in_secs,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn run_online_discovery(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    consent_token: String,
    project_path: String,
    task: String,
    categories: Vec<String>,
    profile: Option<String>,
    plan_digest: String,
) -> Result<OnlineDiscoveryResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let trimmed = task.trim();
    if trimmed.is_empty() || trimmed.len() > 2000 {
        return Err(WorkerError::new(
            "INVALID_TASK",
            "Discovery task must be between 1 and 2,000 characters.",
            "Enter a task description.",
            vec![],
        ));
    }
    let clean_profile = validate_discovery_profile(profile.as_deref())?;
    let clean_cats = validate_discovery_categories(&categories)?;

    let params_digest = ApprovalManager::params_digest(
        "discover.online.v1",
        &json!({
            "task": trimmed,
            "categories": clean_cats,
            "profile": clean_profile,
        }),
    );

    approvals.consume(
        &consent_token,
        "discover.online.execute",
        &valid_path,
        "online-discover",
        &params_digest,
        plan_digest.trim(),
    )?;

    let raw: RawOnlineDiscoveryResult = supervisor.call_typed_cancellable(
        "discover.online.execute",
        json!({
            "project_path": valid_path,
            "task": trimmed,
            "categories": clean_cats,
            "profile": clean_profile,
            "expected_plan_digest": plan_digest.trim(),
        }),
        ONLINE_DISCOVERY_TIMEOUT,
    )?;

    Ok(OnlineDiscoveryResult {
        project_path: raw.project_path,
        online: raw.online,
        rate_limited: raw.rate_limited,
        report: raw.report,
        text: raw.text,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn get_mcp_overview(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
) -> Result<McpOverviewResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    supervisor.call_typed(
        "mcp.status",
        json!({ "project_path": valid_path }),
        DEFAULT_TIMEOUT,
    )
}

#[tauri::command]
pub fn preview_mcp_inspect(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    identifier: String,
    agent: String,
) -> Result<McpInspectPreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let clean_id = identifier.trim();
    if clean_id.is_empty() || clean_id.len() > 200 {
        return Err(WorkerError::new(
            "INVALID_IDENTIFIER",
            "Enter a valid official MCP server identifier.",
            "Example: io.github.modelcontextprotocol/server-postgres",
            vec![],
        ));
    }

    let raw: RawMcpInspectPreview = supervisor.call_typed(
        "mcp.inspect.preview",
        json!({
            "project_path": valid_path,
            "identifier": clean_id,
            "agent": valid_agent,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let params_digest = ApprovalManager::params_digest(
        "mcp.inspect.v1",
        &json!({
            "identifier": raw.identifier,
            "agent": raw.agent,
        }),
    );
    let (tok, ttl) = approvals.issue(
        "mcp.inspect.execute",
        &raw.project_path,
        "online-mcp",
        &params_digest,
        &raw.plan_digest,
    )?;

    Ok(McpInspectPreview {
        project_path: raw.project_path,
        identifier: raw.identifier,
        agent: raw.agent,
        services: raw.services,
        never_transmitted: raw.never_transmitted,
        plan_digest: raw.plan_digest,
        consent_token: tok,
        consent_expires_in_secs: ttl,
        writes: raw.writes,
        executed: raw.executed,
        network: raw.network,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn run_mcp_inspect(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    consent_token: String,
    project_path: String,
    identifier: String,
    agent: String,
    plan_digest: String,
) -> Result<McpInspectResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_agent = validate_integration_agent(&agent)?;
    let clean_id = identifier.trim();

    let params_digest = ApprovalManager::params_digest(
        "mcp.inspect.v1",
        &json!({
            "identifier": clean_id,
            "agent": valid_agent,
        }),
    );

    approvals.consume(
        &consent_token,
        "mcp.inspect.execute",
        &valid_path,
        "online-mcp",
        &params_digest,
        plan_digest.trim(),
    )?;

    supervisor.call_typed_cancellable(
        "mcp.inspect.execute",
        json!({
            "project_path": valid_path,
            "identifier": clean_id,
            "agent": valid_agent,
            "expected_plan_digest": plan_digest.trim(),
        }),
        ONLINE_DISCOVERY_TIMEOUT,
    )
}

#[tauri::command]
pub fn preview_repo_inspect(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    identifiers: Vec<String>,
    compare: bool,
) -> Result<RepoInspectPreview, WorkerError> {
    let cleaned: Vec<String> = identifiers
        .iter()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();
    if cleaned.is_empty() || cleaned.len() > 4 {
        return Err(WorkerError::new(
            "INVALID_REPOSITORIES",
            "Enter 1 repository to inspect or 2 to 4 repositories to compare.",
            "Use owner/repository format (e.g. facebook/react).",
            vec![],
        ));
    }

    let raw: RawRepoInspectPreview = supervisor.call_typed(
        "repos.inspect.preview",
        json!({
            "identifiers": cleaned,
            "compare": compare,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let params_digest = ApprovalManager::params_digest(
        "repos.inspect.v1",
        &json!({
            "identifiers": raw.identifiers,
            "compare": raw.compare,
        }),
    );
    let (tok, ttl) = approvals.issue(
        "repos.inspect.execute",
        "public-github",
        "online-repos",
        &params_digest,
        &raw.plan_digest,
    )?;

    Ok(RepoInspectPreview {
        identifiers: raw.identifiers,
        compare: raw.compare,
        services: raw.services,
        never_transmitted: raw.never_transmitted,
        plan_digest: raw.plan_digest,
        consent_token: tok,
        consent_expires_in_secs: ttl,
        writes: raw.writes,
        executed: raw.executed,
        network: raw.network,
    })
}

#[tauri::command]
pub fn run_repo_inspect(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    consent_token: String,
    identifiers: Vec<String>,
    compare: bool,
    plan_digest: String,
) -> Result<RepoInspectResult, WorkerError> {
    let cleaned: Vec<String> = identifiers
        .iter()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .collect();

    let params_digest = ApprovalManager::params_digest(
        "repos.inspect.v1",
        &json!({
            "identifiers": cleaned,
            "compare": compare,
        }),
    );

    approvals.consume(
        &consent_token,
        "repos.inspect.execute",
        "public-github",
        "online-repos",
        &params_digest,
        plan_digest.trim(),
    )?;

    supervisor.call_typed_cancellable(
        "repos.inspect.execute",
        json!({
            "identifiers": cleaned,
            "compare": compare,
            "expected_plan_digest": plan_digest.trim(),
        }),
        ONLINE_DISCOVERY_TIMEOUT,
    )
}

// --- Phase 11.5.5: Secure Skill Lifecycle Commands ---

fn validate_skill_agent(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim();
    if matches!(trimmed, "antigravity" | "codex" | "claude" | "grok" | "gemini") {
        return Ok(trimmed.to_string());
    }
    Err(WorkerError::new(
        "UNSUPPORTED_SKILL_AGENT",
        "Choose a supported skill destination: Google Antigravity, Codex CLI, Claude Code, Grok Build, or Gemini CLI.",
        "Unsupported assistants cannot receive managed project skills.",
        vec![],
    ))
}

fn validate_sha256_hex(raw: &str, field: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim().to_ascii_lowercase();
    if trimmed.len() == 64 && trimmed.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Ok(trimmed);
    }
    Err(WorkerError::new(
        "INVALID_DIGEST",
        format!("Invalid {field} format."),
        "Re-inspect the quarantined skill and try again.",
        vec![],
    ))
}

fn validate_commit_sha(raw: &str) -> Result<String, WorkerError> {
    let trimmed = raw.trim().to_ascii_lowercase();
    if trimmed.len() == 40 && trimmed.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Ok(trimmed);
    }
    Err(WorkerError::new(
        "INVALID_COMMIT_SHA",
        "Pinned commit SHA must be 40 hexadecimal characters.",
        "Enter the full 40-character Git commit SHA.",
        vec![],
    ))
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InstalledSkillItem {
    pub name: String,
    pub repository: String,
    pub commit_sha: String,
    pub skill_path: String,
    pub digest: String,
    pub previous_digest: Option<String>,
    pub destination: String,
    pub owners: Vec<String>,
    pub shared_destination: bool,
    pub shared_hosts: Vec<String>,
    pub installed_at: String,
    pub license_name: String,
    pub license_status: String,
    pub security: String,
    pub integrity_match: bool,
    pub integrity_status: String,
    pub rollback_allowed: bool,
    pub file_count: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuarantinedSkillSummary {
    pub digest: String,
    pub name: String,
    pub repository: String,
    pub commit_sha: String,
    pub skill_path: String,
    pub license_name: String,
    pub license_status: String,
    pub security: String,
    pub findings: Vec<String>,
    pub self_contained: bool,
    pub install_allowed: bool,
    pub file_count: u64,
    pub tampered: bool,
    pub error: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillsListResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    installed: Vec<InstalledSkillItem>,
    quarantined: Vec<QuarantinedSkillSummary>,
    supported_agents: Vec<String>,
    note: String,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct SkillsListResult {
    pub project_path: String,
    pub project_id: String,
    pub installed: Vec<InstalledSkillItem>,
    pub quarantined: Vec<QuarantinedSkillSummary>,
    pub supported_agents: Vec<String>,
    pub note: String,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SkillVerifyRow {
    pub destination: String,
    pub digest: String,
    #[serde(rename = "match")]
    pub matched: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillsVerifyResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    results: Vec<SkillVerifyRow>,
    all_verified: bool,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct SkillsVerifyResult {
    pub project_path: String,
    pub results: Vec<SkillVerifyRow>,
    pub all_verified: bool,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SkillQuarantineLimits {
    pub max_files: u64,
    pub max_file_bytes: u64,
    pub max_total_bytes: u64,
    pub max_depth: u64,
    pub max_requests: u64,
    pub max_seconds: u64,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillQuarantinePreview {
    project_path: String,
    project_id: String,
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    repository: String,
    commit_sha: String,
    skill_path: String,
    services: Vec<OutboundServiceNotice>,
    never_transmitted: Vec<String>,
    limits: SkillQuarantineLimits,
    plan_digest: String,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct SkillQuarantinePreview {
    pub project_path: String,
    pub project_id: String,
    pub repository: String,
    pub commit_sha: String,
    pub skill_path: String,
    pub services: Vec<OutboundServiceNotice>,
    pub never_transmitted: Vec<String>,
    pub limits: SkillQuarantineLimits,
    pub plan_digest: String,
    pub consent_token: String,
    pub consent_expires_in_secs: u64,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillQuarantineResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    digest: String,
    name: String,
    repository: String,
    commit_sha: String,
    skill_path: String,
    license_name: String,
    license_status: String,
    security: String,
    findings: Vec<String>,
    self_contained: bool,
    install_allowed: bool,
    file_count: u64,
    requests: u64,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct SkillQuarantineResult {
    pub project_path: String,
    pub project_id: String,
    pub digest: String,
    pub name: String,
    pub repository: String,
    pub commit_sha: String,
    pub skill_path: String,
    pub license_name: String,
    pub license_status: String,
    pub security: String,
    pub findings: Vec<String>,
    pub self_contained: bool,
    pub install_allowed: bool,
    pub file_count: u64,
    pub requests: u64,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QuarantinedSkillFile {
    pub path: String,
    pub sha256: String,
    pub bytes: u64,
    pub executable: bool,
    pub excerpt: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SkillSharedImpact {
    pub is_shared_destination: bool,
    pub shared_hosts: Vec<String>,
    pub existing_owners: Vec<String>,
    pub existing_digest: String,
    pub same_digest_attach: bool,
    pub conflicting_owner_block: bool,
    pub warning: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillInspectReport {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    digest: String,
    name: String,
    repository: String,
    commit_sha: String,
    tree_sha: String,
    skill_path: String,
    target_agent: String,
    target_destination: String,
    adapter_note: String,
    license_name: String,
    license_status: String,
    security: String,
    findings: Vec<String>,
    self_contained: bool,
    install_allowed: bool,
    passed_checks: Vec<String>,
    warnings: Vec<String>,
    rejected_reasons: Vec<String>,
    unknown_items: Vec<String>,
    files: Vec<QuarantinedSkillFile>,
    shared_impact: SkillSharedImpact,
    destination_state: String,
    can_approve_and_install: bool,
    blocking_reason: String,
    approval_preview_digest: String,
    inspection_disclaimer: String,
    writes: bool,
    network: String,
}

#[derive(Debug, Serialize)]
pub struct SkillInspectReport {
    pub project_path: String,
    pub project_id: String,
    pub digest: String,
    pub name: String,
    pub repository: String,
    pub commit_sha: String,
    pub tree_sha: String,
    pub skill_path: String,
    pub target_agent: String,
    pub target_destination: String,
    pub adapter_note: String,
    pub license_name: String,
    pub license_status: String,
    pub security: String,
    pub findings: Vec<String>,
    pub self_contained: bool,
    pub install_allowed: bool,
    pub passed_checks: Vec<String>,
    pub warnings: Vec<String>,
    pub rejected_reasons: Vec<String>,
    pub unknown_items: Vec<String>,
    pub files: Vec<QuarantinedSkillFile>,
    pub shared_impact: SkillSharedImpact,
    pub destination_state: String,
    pub can_approve_and_install: bool,
    pub blocking_reason: String,
    pub approval_preview_digest: String,
    pub approval_token: Option<String>,
    pub approval_expires_in_secs: Option<u64>,
    pub inspection_disclaimer: String,
    pub writes: bool,
    pub network: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillInstallResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    action: String,
    digest: String,
    destination: String,
    owners: Vec<String>,
    verified: bool,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct SkillInstallResult {
    pub project_path: String,
    pub project_id: String,
    pub action: String,
    pub digest: String,
    pub destination: String,
    pub owners: Vec<String>,
    pub verified: bool,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillManagePreview {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    name: String,
    destination: String,
    operation: String,
    agent: String,
    owners: Vec<String>,
    remaining_owners: Vec<String>,
    current_digest: String,
    previous_digest: Option<String>,
    integrity_match: bool,
    planned_action: String,
    can_apply: bool,
    blocking_reason: String,
    preview_digest: String,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct SkillManagePreview {
    pub project_path: String,
    pub project_id: String,
    pub name: String,
    pub destination: String,
    pub operation: String,
    pub agent: String,
    pub owners: Vec<String>,
    pub remaining_owners: Vec<String>,
    pub current_digest: String,
    pub previous_digest: Option<String>,
    pub integrity_match: bool,
    pub planned_action: String,
    pub can_apply: bool,
    pub blocking_reason: String,
    pub preview_digest: String,
    pub approval_token: Option<String>,
    pub approval_expires_in_secs: Option<u64>,
    pub writes: bool,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawSkillManageResult {
    #[allow(dead_code)]
    home: String,
    #[allow(dead_code)]
    home_source: String,
    project_path: String,
    project_id: String,
    action: String,
    destination: String,
    restored: Option<String>,
    removed_agent: Option<String>,
    remaining_owners: Vec<String>,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct SkillManageResult {
    pub project_path: String,
    pub project_id: String,
    pub action: String,
    pub destination: String,
    pub restored: Option<String>,
    pub removed_agent: Option<String>,
    pub remaining_owners: Vec<String>,
    pub writes: bool,
}

#[tauri::command]
pub fn list_project_skills(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
) -> Result<SkillsListResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let raw: RawSkillsListResult = supervisor.call_typed(
        "skills.list",
        json!({ "project_path": valid_path }),
        DEFAULT_TIMEOUT,
    )?;
    Ok(SkillsListResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        installed: raw.installed,
        quarantined: raw.quarantined,
        supported_agents: raw.supported_agents,
        note: raw.note,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
pub fn verify_project_skills(
    supervisor: State<'_, WorkerSupervisor>,
    project_path: String,
) -> Result<SkillsVerifyResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let raw: RawSkillsVerifyResult = supervisor.call_typed(
        "skills.verify",
        json!({ "project_path": valid_path }),
        DEFAULT_TIMEOUT,
    )?;
    Ok(SkillsVerifyResult {
        project_path: raw.project_path,
        results: raw.results,
        all_verified: raw.all_verified,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
pub fn preview_skill_quarantine(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    repository: String,
    commit_sha: String,
    skill_path: String,
) -> Result<SkillQuarantinePreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_sha = validate_commit_sha(&commit_sha)?;
    let clean_repo = repository.trim();
    let clean_skill_path = skill_path.trim();

    let raw: RawSkillQuarantinePreview = supervisor.call_typed(
        "skills.quarantine.preview",
        json!({
            "project_path": valid_path,
            "repository": clean_repo,
            "commit_sha": valid_sha,
            "skill_path": clean_skill_path,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let params_digest = ApprovalManager::params_digest(
        "skills.quarantine.v1",
        &json!({
            "repository": raw.repository,
            "commit_sha": raw.commit_sha,
            "skill_path": raw.skill_path,
        }),
    );
    let (tok, ttl) = approvals.issue(
        "skills.quarantine.execute",
        &raw.project_path,
        &raw.project_id,
        &params_digest,
        &raw.plan_digest,
    )?;

    Ok(SkillQuarantinePreview {
        project_path: raw.project_path,
        project_id: raw.project_id,
        repository: raw.repository,
        commit_sha: raw.commit_sha,
        skill_path: raw.skill_path,
        services: raw.services,
        never_transmitted: raw.never_transmitted,
        limits: raw.limits,
        plan_digest: raw.plan_digest,
        consent_token: tok,
        consent_expires_in_secs: ttl,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn run_skill_quarantine(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    consent_token: String,
    project_path: String,
    project_id: String,
    repository: String,
    commit_sha: String,
    skill_path: String,
    plan_digest: String,
) -> Result<SkillQuarantineResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_sha = validate_commit_sha(&commit_sha)?;
    let clean_repo = repository.trim();
    let clean_skill_path = skill_path.trim();

    let params_digest = ApprovalManager::params_digest(
        "skills.quarantine.v1",
        &json!({
            "repository": clean_repo,
            "commit_sha": valid_sha,
            "skill_path": clean_skill_path,
        }),
    );

    approvals.consume(
        &consent_token,
        "skills.quarantine.execute",
        &valid_path,
        project_id.trim(),
        &params_digest,
        plan_digest.trim(),
    )?;

    let raw: RawSkillQuarantineResult = supervisor.call_typed_cancellable(
        "skills.quarantine.execute",
        json!({
            "project_path": valid_path,
            "repository": clean_repo,
            "commit_sha": valid_sha,
            "skill_path": clean_skill_path,
            "expected_plan_digest": plan_digest.trim(),
        }),
        ONLINE_DISCOVERY_TIMEOUT,
    )?;

    Ok(SkillQuarantineResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        digest: raw.digest,
        name: raw.name,
        repository: raw.repository,
        commit_sha: raw.commit_sha,
        skill_path: raw.skill_path,
        license_name: raw.license_name,
        license_status: raw.license_status,
        security: raw.security,
        findings: raw.findings,
        self_contained: raw.self_contained,
        install_allowed: raw.install_allowed,
        file_count: raw.file_count,
        requests: raw.requests,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
pub fn inspect_quarantined_skill(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    digest: String,
    agent: Option<String>,
) -> Result<SkillInspectReport, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_digest = validate_sha256_hex(&digest, "quarantine digest")?;
    let clean_agent = match agent {
        Some(raw) if !raw.trim().is_empty() => validate_skill_agent(&raw)?,
        _ => String::new(),
    };

    let raw: RawSkillInspectReport = supervisor.call_typed(
        "skills.inspect",
        json!({
            "project_path": valid_path,
            "digest": valid_digest,
            "agent": clean_agent,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let (approval_token, approval_expires_in_secs) = if raw.can_approve_and_install {
        let params_digest = ApprovalManager::params_digest(
            "skills.install.v1",
            &json!({
                "digest": raw.digest,
                "agent": raw.target_agent,
                "destination": raw.target_destination,
            }),
        );
        let (tok, ttl) = approvals.issue(
            "skills.install.apply",
            &raw.project_path,
            &raw.project_id,
            &params_digest,
            &raw.approval_preview_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(SkillInspectReport {
        project_path: raw.project_path,
        project_id: raw.project_id,
        digest: raw.digest,
        name: raw.name,
        repository: raw.repository,
        commit_sha: raw.commit_sha,
        tree_sha: raw.tree_sha,
        skill_path: raw.skill_path,
        target_agent: raw.target_agent,
        target_destination: raw.target_destination,
        adapter_note: raw.adapter_note,
        license_name: raw.license_name,
        license_status: raw.license_status,
        security: raw.security,
        findings: raw.findings,
        self_contained: raw.self_contained,
        install_allowed: raw.install_allowed,
        passed_checks: raw.passed_checks,
        warnings: raw.warnings,
        rejected_reasons: raw.rejected_reasons,
        unknown_items: raw.unknown_items,
        files: raw.files,
        shared_impact: raw.shared_impact,
        destination_state: raw.destination_state,
        can_approve_and_install: raw.can_approve_and_install,
        blocking_reason: raw.blocking_reason,
        approval_preview_digest: raw.approval_preview_digest,
        approval_token,
        approval_expires_in_secs,
        inspection_disclaimer: raw.inspection_disclaimer,
        writes: raw.writes,
        network: raw.network,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn confirm_skill_install(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    project_path: String,
    project_id: String,
    digest: String,
    agent: String,
    destination: String,
    preview_digest: String,
) -> Result<SkillInstallResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let valid_digest = validate_sha256_hex(&digest, "quarantine digest")?;
    let valid_agent = validate_skill_agent(&agent)?;
    let _guard = approvals.mutation_guard()?;

    let params_digest = ApprovalManager::params_digest(
        "skills.install.v1",
        &json!({
            "digest": valid_digest,
            "agent": valid_agent,
            "destination": destination.trim(),
        }),
    );

    approvals.consume(
        &approval_token,
        "skills.install.apply",
        &valid_path,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    let raw: RawSkillInstallResult = supervisor.call_typed(
        "skills.install.apply",
        json!({
            "project_path": valid_path,
            "digest": valid_digest,
            "agent": valid_agent,
            "expected_preview_digest": preview_digest.trim(),
        }),
        DEFAULT_TIMEOUT,
    )?;

    Ok(SkillInstallResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        action: raw.action,
        digest: raw.digest,
        destination: raw.destination,
        owners: raw.owners,
        verified: raw.verified,
        writes: raw.writes,
    })
}

#[tauri::command]
pub fn preview_skill_manage(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    project_path: String,
    destination: String,
    operation: String,
    agent: Option<String>,
) -> Result<SkillManagePreview, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let clean_op = operation.trim();
    if !matches!(clean_op, "rollback" | "remove") {
        return Err(WorkerError::new(
            "INVALID_OPERATION",
            "Unsupported skill management action.",
            "Choose Roll back or Remove.",
            vec![],
        ));
    }
    let clean_agent = match agent {
        Some(raw) if !raw.trim().is_empty() => validate_skill_agent(&raw)?,
        _ => String::new(),
    };

    let raw: RawSkillManagePreview = supervisor.call_typed(
        "skills.manage.preview",
        json!({
            "project_path": valid_path,
            "destination": destination.trim(),
            "operation": clean_op,
            "agent": clean_agent,
        }),
        DEFAULT_TIMEOUT,
    )?;

    let (approval_token, approval_expires_in_secs) = if raw.can_apply {
        let params_digest = ApprovalManager::params_digest(
            "skills.manage.v1",
            &json!({
                "destination": raw.destination,
                "operation": raw.operation,
                "agent": raw.agent,
            }),
        );
        let (tok, ttl) = approvals.issue(
            "skills.manage.apply",
            &raw.project_path,
            &raw.project_id,
            &params_digest,
            &raw.preview_digest,
        )?;
        (Some(tok), Some(ttl))
    } else {
        (None, None)
    };

    Ok(SkillManagePreview {
        project_path: raw.project_path,
        project_id: raw.project_id,
        name: raw.name,
        destination: raw.destination,
        operation: raw.operation,
        agent: raw.agent,
        owners: raw.owners,
        remaining_owners: raw.remaining_owners,
        current_digest: raw.current_digest,
        previous_digest: raw.previous_digest,
        integrity_match: raw.integrity_match,
        planned_action: raw.planned_action,
        can_apply: raw.can_apply,
        blocking_reason: raw.blocking_reason,
        preview_digest: raw.preview_digest,
        approval_token,
        approval_expires_in_secs,
        writes: raw.writes,
    })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub fn confirm_skill_manage(
    supervisor: State<'_, WorkerSupervisor>,
    approvals: State<'_, ApprovalManager>,
    approval_token: String,
    project_path: String,
    project_id: String,
    destination: String,
    operation: String,
    agent: Option<String>,
    preview_digest: String,
) -> Result<SkillManageResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let clean_op = operation.trim();
    if !matches!(clean_op, "rollback" | "remove") {
        return Err(WorkerError::new(
            "INVALID_OPERATION",
            "Unsupported skill management action.",
            "Choose Roll back or Remove.",
            vec![],
        ));
    }
    let clean_agent = match agent {
        Some(raw) if !raw.trim().is_empty() => validate_skill_agent(&raw)?,
        _ => String::new(),
    };
    let _guard = approvals.mutation_guard()?;

    let params_digest = ApprovalManager::params_digest(
        "skills.manage.v1",
        &json!({
            "destination": destination.trim(),
            "operation": clean_op,
            "agent": clean_agent,
        }),
    );

    approvals.consume(
        &approval_token,
        "skills.manage.apply",
        &valid_path,
        project_id.trim(),
        &params_digest,
        preview_digest.trim(),
    )?;

    let raw: RawSkillManageResult = supervisor.call_typed(
        "skills.manage.apply",
        json!({
            "project_path": valid_path,
            "destination": destination.trim(),
            "operation": clean_op,
            "agent": clean_agent,
            "expected_preview_digest": preview_digest.trim(),
        }),
        DEFAULT_TIMEOUT,
    )?;

    Ok(SkillManageResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        action: raw.action,
        destination: raw.destination,
        restored: raw.restored,
        removed_agent: raw.removed_agent,
        remaining_owners: raw.remaining_owners,
        writes: raw.writes,
    })
}

#[cfg(test)]
mod tests {
    use super::folder_picker_title;

    #[test]
    fn folder_picker_title_localizes_tr_and_falls_back_to_en() {
        assert_eq!(folder_picker_title(Some("tr")), "Proje klasörü seçin");
        assert_eq!(folder_picker_title(Some(" tr ")), "Proje klasörü seçin");
        assert_eq!(folder_picker_title(Some("en")), "Choose a project folder");
        assert_eq!(folder_picker_title(None), "Choose a project folder");
        assert_eq!(folder_picker_title(Some("fr")), "Choose a project folder");
    }
}
