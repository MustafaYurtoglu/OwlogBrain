//! Explicitly typed, read-only Tauri IPC commands for Phase 11.4.
//!
//! No generic RPC forwarding, no shell execution, no arbitrary CLI pass-through,
//! and no mutating or online operations are exposed.

use crate::worker::{WorkerError, WorkerSupervisor, DEFAULT_TIMEOUT};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::Path;
use tauri::State;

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
    counts: MemoryCounts,
    writes: bool,
}

#[derive(Debug, Serialize)]
pub struct MemoryListResult {
    pub project_id: Option<String>,
    pub records: Vec<MemoryRecordItem>,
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
) -> Result<DesktopSnapshot, WorkerError> {
    supervisor.restart()?;
    collect_snapshot(&supervisor)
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
    Ok(ProjectAgentsResult {
        project_path: raw.project_path,
        project_id: raw.project_id,
        integration: field_str(&raw.fields, "integration", "not-applied"),
        agents_md: field_str(&raw.fields, "AGENTS.md", "not rendered"),
        claude_md: field_str(&raw.fields, "CLAUDE.md", "not rendered"),
        gemini_md: field_str(&raw.fields, "GEMINI.md", "not rendered"),
        hooks: field_str(&raw.fields, "hooks", "not installed"),
        launcher_state: field_str(&raw.fields, "launcher_state", "unknown"),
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
) -> Result<MemoryListResult, WorkerError> {
    let mut params = serde_json::Map::new();
    if let Some(raw) = project_path {
        params.insert("project_path".into(), Value::String(validate_project_path(&raw)?));
    }
    params.insert("include_global".into(), Value::Bool(include_global));
    params.insert("include_observed".into(), Value::Bool(include_observed));
    params.insert("limit".into(), Value::Number(100.into()));

    let raw: RawMemoryList =
        supervisor.call_typed("memory.list", Value::Object(params), DEFAULT_TIMEOUT)?;
    Ok(MemoryListResult {
        project_id: raw.project_id,
        records: raw.records,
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
) -> Result<CheckpointsBundleResult, WorkerError> {
    let valid_path = validate_project_path(&project_path)?;
    let list_res: RawCheckpointList = supervisor.call_typed(
        "checkpoint.list",
        json!({ "project_path": valid_path }),
        DEFAULT_TIMEOUT,
    )?;
    let resume_res: RawCheckpointResume = supervisor.call_typed(
        "checkpoint.resume",
        json!({ "project_path": valid_path, "include_observed": include_observed }),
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
            "profile": "quick",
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
