//! Explicitly typed, read-only Tauri IPC commands for Phase 11.3.
//!
//! No generic RPC forwarding, no shell execution, no arbitrary CLI pass-through,
//! and no mutating or online operations are exposed.

use crate::worker::{WorkerError, WorkerSupervisor, DEFAULT_TIMEOUT};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::HashMap;
use tauri::State;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineVersionPayload {
    engine_version: String,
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
    max_request_bytes: u64,
    max_response_bytes: u64,
    methods: Vec<String>,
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
    #[allow(dead_code)]
    project_path: Option<String>,
    #[allow(dead_code)]
    project_id: Option<String>,
    agents: Vec<HashMap<String, String>>,
    #[allow(dead_code)]
    fields: HashMap<String, serde_json::Value>,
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
    pub reads: String,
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

fn collect_snapshot(supervisor: &WorkerSupervisor) -> Result<DesktopSnapshot, WorkerError> {
    let version: EngineVersionPayload =
        supervisor.call_typed("system.version", json!({}), DEFAULT_TIMEOUT)?;
    let capabilities: EngineCapabilitiesPayload =
        supervisor.call_typed("system.capabilities", json!({}), DEFAULT_TIMEOUT)?;
    let health: EngineHealthPayload =
        supervisor.call_typed("system.health", json!({}), DEFAULT_TIMEOUT)?;
    let agents_raw: AgentsStatusPayload =
        supervisor.call_typed("agents.status", json!({}), DEFAULT_TIMEOUT)?;

    let _ = health.home; // Keep full host home path out of the Phase 11.3 UI overview.

    let agents = agents_raw
        .agents
        .into_iter()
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
            let reads = entry
                .get("reads")
                .cloned()
                .unwrap_or_else(|| "none".into());
            let detected = binary.is_some() || app.is_some();
            let executed = entry.get("executed").map(|v| v == "yes").unwrap_or(false);
            DetectedAgent {
                id,
                support,
                binary,
                app,
                bundle,
                reads,
                detected,
                executed,
            }
        })
        .collect();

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
        agents,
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
