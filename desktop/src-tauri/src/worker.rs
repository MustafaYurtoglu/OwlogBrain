//! Rust supervisor for the bundled isolated Python JSON-RPC 2.0 worker.

use crate::process_control::{self, ProcessGuard};
use crate::protocol::{
    read_response, sanitize_diagnostic, write_request, JsonRpcResponse, ProtocolError,
    PROTOCOL_VERSION,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::time::Duration;

pub const DEFAULT_TIMEOUT: Duration = Duration::from_secs(10);
pub const INIT_TIMEOUT: Duration = Duration::from_secs(10);
pub const SHUTDOWN_TIMEOUT: Duration = Duration::from_millis(1500);
const MAX_STDERR_LINES: usize = 20;

#[derive(Debug, Clone, Serialize)]
pub struct WorkerError {
    pub code: String,
    pub message: String,
    pub actionable_hint: String,
    pub diagnostics: Vec<String>,
}

impl WorkerError {
    pub fn new(
        code: impl Into<String>,
        message: impl Into<String>,
        hint: impl Into<String>,
        diagnostics: Vec<String>,
    ) -> Self {
        Self {
            code: code.into(),
            message: sanitize_diagnostic(&message.into()),
            actionable_hint: hint.into(),
            diagnostics,
        }
    }
}

#[derive(Debug, Clone)]
pub struct RuntimePaths {
    pub python_bin: PathBuf,
    pub worker_script: PathBuf,
    pub source_label: String,
}

#[cfg(windows)]
fn normalize_resources_dir(path: &Path) -> PathBuf {
    let text = path.to_string_lossy();
    if let Some(stripped) = text.strip_prefix(r"\\?\") {
        let bytes = stripped.as_bytes();
        if bytes.len() >= 3 && bytes[0].is_ascii_alphabetic() && bytes[1] == b':' && bytes[2] == b'\\' {
            return PathBuf::from(stripped);
        }
    }
    path.to_path_buf()
}

#[cfg(not(windows))]
fn normalize_resources_dir(path: &Path) -> PathBuf {
    path.to_path_buf()
}

impl RuntimePaths {
    /// Locate the bundled Python runtime inside a resources root directory.
    /// Never falls back to system Python or PATH.
    pub fn from_resources_dir(resources_dir: &Path, source_label: &str) -> Result<Self, WorkerError> {
        let normalized_root = normalize_resources_dir(resources_dir);
        let rel_python = if cfg!(windows) {
            Path::new("python").join("python.exe")
        } else {
            Path::new("python").join("bin").join("python3")
        };
        let python_bin = normalized_root.join(rel_python);
        let worker_script = normalized_root.join("owlog_worker.py");
        let owlog_pkg = normalized_root.join("owlog").join("rpc.py");

        if !python_bin.is_file() {
            return Err(WorkerError::new(
                "RUNTIME_MISSING",
                "Bundled Python runtime binary was not found in application resources.",
                "Run `python3 -B scripts/prepare_runtime.py` inside `desktop/` before launching in development, or reinstall the application bundle.",
                vec![],
            ));
        }
        if !worker_script.is_file() || !owlog_pkg.is_file() {
            return Err(WorkerError::new(
                "WORKER_MISSING",
                "Bundled OwlogBrain worker resources are incomplete.",
                "Re-run `python3 -B scripts/prepare_runtime.py` to stage the read-only OwlogBrain Python package and bootstrapper.",
                vec![],
            ));
        }

        Ok(Self {
            python_bin,
            worker_script,
            source_label: source_label.to_string(),
        })
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
#[allow(dead_code)]
struct InitializeResult {
    protocol_version: String,
    supported_protocols: Vec<String>,
    engine_version: String,
    mode: String,
    methods: Vec<String>,
}

struct ActiveWorker {
    child: Child,
    guard: Option<ProcessGuard>,
    stdin: Option<ChildStdin>,
    responses: Receiver<Result<JsonRpcResponse, ProtocolError>>,
    stderr_lines: Arc<Mutex<VecDeque<String>>>,
    next_id: u64,
    #[allow(dead_code)]
    pid: u32,
}

impl ActiveWorker {
    fn diagnostics(&self) -> Vec<String> {
        self.stderr_lines
            .lock()
            .map(|q| q.iter().cloned().collect())
            .unwrap_or_default()
    }

    fn call_raw(
        &mut self,
        method: &str,
        params: Value,
        timeout: Duration,
    ) -> Result<Value, WorkerError> {
        let id = self.next_id;
        self.next_id = self.next_id.wrapping_add(1).max(1);

        if self.stdin.is_none() {
            return Err(WorkerError::new(
                "PIPE_CLOSED",
                "Worker input pipe is closed.",
                "Restart the local engine.",
                self.diagnostics(),
            ));
        }

        if let Err(err) = write_request(self.stdin.as_mut().expect("stdin checked"), id, method, params) {
            return Err(WorkerError::new(
                "IPC_WRITE_FAILED",
                err.to_string(),
                "Restart the local engine to re-establish the pipe.",
                self.diagnostics(),
            ));
        }

        match self.responses.recv_timeout(timeout) {
            Ok(Ok(resp)) => {
                let matched = resp
                    .id
                    .as_ref()
                    .and_then(|v| v.as_u64())
                    .map(|v| v == id)
                    .unwrap_or(false);
                if !matched {
                    return Err(WorkerError::new(
                        "IPC_ID_MISMATCH",
                        "Worker returned a response with an unexpected request ID.",
                        "Restart the local engine.",
                        self.diagnostics(),
                    ));
                }
                if let Some(err) = resp.error {
                    return Err(WorkerError::new(
                        format!("RPC_{}", err.code),
                        err.message,
                        "Inspect the error details or restart the local engine.",
                        self.diagnostics(),
                    ));
                }
                resp.result.ok_or_else(|| {
                    WorkerError::new(
                        "IPC_EMPTY_RESULT",
                        "Worker response did not include a result payload.",
                        "Restart the local engine.",
                        self.diagnostics(),
                    )
                })
            }
            Ok(Err(proto_err)) => Err(WorkerError::new(
                "IPC_PROTOCOL_ERROR",
                proto_err.to_string(),
                "Restart the local engine.",
                self.diagnostics(),
            )),
            Err(RecvTimeoutError::Timeout) => Err(WorkerError::new(
                "IPC_TIMEOUT",
                format!("Engine request '{method}' exceeded the {}s deadline.", timeout.as_secs()),
                "The local worker was stopped safely to prevent hangs. Click Restart Engine to retry.",
                self.diagnostics(),
            )),
            Err(RecvTimeoutError::Disconnected) => Err(WorkerError::new(
                "WORKER_EXITED",
                "The local OwlogBrain engine exited unexpectedly.",
                "Click Restart Engine. If this persists, check that the bundled runtime resources are intact.",
                self.diagnostics(),
            )),
        }
    }

    fn shutdown_gracefully(mut self) {
        if let Some(stdin) = self.stdin.as_mut() {
            let id = self.next_id;
            if write_request(stdin, id, "system.shutdown", json!({})).is_ok() {
                let _ = self.responses.recv_timeout(SHUTDOWN_TIMEOUT);
            }
        }
        // Close stdin so worker exits immediately even if shutdown reply timed out.
        self.stdin.take();
        process_control::terminate_child(&mut self.child, self.guard.take());
    }
}

struct SupervisorState {
    worker: Option<ActiveWorker>,
    shutting_down: bool,
}

pub struct WorkerSupervisor {
    runtime: Result<RuntimePaths, WorkerError>,
    active: Mutex<SupervisorState>,
    /// Synchronizes mid-flight online cancellation with child reaping so a PID can
    /// never be signaled after `child.wait()` / handle close (preventing PID reuse).
    /// Set only while a cancellable online RPC is in flight.
    cancellable_target: Mutex<Option<u32>>,
}

struct CancelTargetGuard<'a>(&'a Mutex<Option<u32>>);
impl Drop for CancelTargetGuard<'_> {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.lock() {
            *guard = None;
        }
    }
}

impl WorkerSupervisor {
    pub fn new(runtime: Result<RuntimePaths, WorkerError>) -> Self {
        Self {
            runtime,
            active: Mutex::new(SupervisorState {
                worker: None,
                shutting_down: false,
            }),
            cancellable_target: Mutex::new(None),
        }
    }

    pub fn runtime_source(&self) -> String {
        match &self.runtime {
            Ok(rt) => rt.source_label.clone(),
            Err(_) => "unavailable".to_string(),
        }
    }

    /// Best-effort startup warm-up: spawn and handshake the bundled Python worker
    /// in parallel with WebView initialization so the first UI RPC returns promptly.
    /// Serialized under the same mutex as foreground RPCs and `shutdown()`, so it
    /// can never spawn a duplicate worker or spawn after shutdown has begun.
    /// Any error is intentionally ignored here so the first foreground IPC call still
    /// surfaces structured errors to the user through the standard path.
    pub fn warm_up(&self) {
        if let Ok(mut state) = self.active.lock() {
            if state.shutting_down || state.worker.is_some() {
                return;
            }
            if let Ok(worker) = self.spawn_and_initialize() {
                state.worker = Some(worker);
            }
        }
    }

    /// Execute one allowlisted RPC call with automatic startup and cleanup on failure.
    pub fn call_typed<T: for<'de> Deserialize<'de>>(
        &self,
        method: &str,
        params: Value,
        timeout: Duration,
    ) -> Result<T, WorkerError> {
        self.call_typed_internal(method, params, timeout, false)
    }

    /// Execute one read-only online RPC call that may be actively cancelled mid-flight.
    pub fn call_typed_cancellable<T: for<'de> Deserialize<'de>>(
        &self,
        method: &str,
        params: Value,
        timeout: Duration,
    ) -> Result<T, WorkerError> {
        self.call_typed_internal(method, params, timeout, true)
    }

    /// Actively terminate an in-flight cancellable online call without disturbing mutations
    /// or risking PID reuse after child reaping.
    pub fn cancel_active_online(&self) -> bool {
        let mut target = match self.cancellable_target.lock() {
            Ok(guard) => guard,
            Err(_) => return false,
        };
        let Some(pid) = target.take() else {
            return false;
        };
        // Signal while holding `cancellable_target` so `CancelTargetGuard::drop` cannot
        // release the worker to `shutdown_gracefully()` / `child.wait()` before signaling completes.
        process_control::signal_cancel_pid(pid);
        true
    }

    fn call_typed_internal<T: for<'de> Deserialize<'de>>(
        &self,
        method: &str,
        params: Value,
        timeout: Duration,
        cancellable_online: bool,
    ) -> Result<T, WorkerError> {
        let mut state = self.active.lock().map_err(|_| {
            WorkerError::new(
                "SUPERVISOR_LOCK",
                "Engine supervisor state lock was poisoned.",
                "Restart OwlogBrain.",
                vec![],
            )
        })?;

        if state.shutting_down {
            return Err(WorkerError::new(
                "WORKER_SHUTTING_DOWN",
                "The local OwlogBrain engine is shutting down.",
                "Relaunch OwlogBrain.",
                vec![],
            ));
        }

        if state.worker.is_none() {
            let worker = self.spawn_and_initialize()?;
            state.worker = Some(worker);
        }

        let call_result = {
            let worker = state.worker.as_mut().expect("worker initialized");
            let _cancel_guard = if cancellable_online {
                if let Ok(mut target) = self.cancellable_target.lock() {
                    *target = Some(worker.pid);
                }
                Some(CancelTargetGuard(&self.cancellable_target))
            } else {
                None
            };
            worker.call_raw(method, params, timeout)
        };

        match call_result {
            Ok(value) => serde_json::from_value(value).map_err(|err| {
                WorkerError::new(
                    "SCHEMA_MISMATCH",
                    format!("Engine response failed typed validation: {err}"),
                    "Ensure the desktop shell and bundled OwlogBrain Python package versions match.",
                    state.worker.as_ref().map(|w| w.diagnostics()).unwrap_or_default(),
                )
            }),
            Err(err) => {
                // On framing, timeout, mismatch, or unexpected exit errors, recycle worker cleanly.
                let fatal = matches!(
                    err.code.as_str(),
                    "PIPE_CLOSED"
                        | "IPC_WRITE_FAILED"
                        | "IPC_ID_MISMATCH"
                        | "IPC_PROTOCOL_ERROR"
                        | "IPC_TIMEOUT"
                        | "WORKER_EXITED"
                );
                if fatal {
                    if let Some(old) = state.worker.take() {
                        old.shutdown_gracefully();
                    }
                }
                Err(err)
            }
        }
    }

    pub fn restart(&self) -> Result<(), WorkerError> {
        let mut state = self.active.lock().map_err(|_| {
            WorkerError::new(
                "SUPERVISOR_LOCK",
                "Engine supervisor state lock was poisoned.",
                "Restart OwlogBrain.",
                vec![],
            )
        })?;
        if state.shutting_down {
            return Err(WorkerError::new(
                "WORKER_SHUTTING_DOWN",
                "The local OwlogBrain engine is shutting down.",
                "Relaunch OwlogBrain.",
                vec![],
            ));
        }
        if let Some(old) = state.worker.take() {
            old.shutdown_gracefully();
        }
        let fresh = self.spawn_and_initialize()?;
        state.worker = Some(fresh);
        Ok(())
    }

    pub fn shutdown(&self) {
        if let Ok(mut state) = self.active.lock() {
            state.shutting_down = true;
            if let Some(worker) = state.worker.take() {
                worker.shutdown_gracefully();
            }
        }
    }

    #[cfg(test)]
    fn active_pid(&self) -> Option<u32> {
        self.active.lock().ok().and_then(|s| s.worker.as_ref().map(|w| w.pid))
    }

    fn spawn_and_initialize(&self) -> Result<ActiveWorker, WorkerError> {
        let rt = self.runtime.as_ref().map_err(Clone::clone)?;

        let mut cmd = Command::new(&rt.python_bin);
        cmd.arg("-I")
            .arg("-B")
            .arg("-u")
            .arg("-X")
            .arg("utf8=1")
            .arg(&rt.worker_script)
            .arg("--allow-approved-writes")
            .arg("--allow-consented-online")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .env_clear();

        // Forward only a minimal platform environment allowlist (never PYTHONPATH/PYTHONHOME).
        for key in [
            "PATH",
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "SYSTEMROOT",
            "COMSPEC",
            "TEMP",
            "TMP",
            "OWLOG_HOME",
            "OWLOG_EXCLUDE_PROJECTS",
        ] {
            if let Ok(val) = std::env::var(key) {
                cmd.env(key, val);
            }
        }

        process_control::configure_command(&mut cmd);

        let mut child = cmd.spawn().map_err(|err| {
            WorkerError::new(
                "SPAWN_FAILED",
                format!("Failed to launch bundled Python worker: {err}"),
                "Verify the bundled runtime permissions and architecture match this machine.",
                vec![],
            )
        })?;

        let guard = match process_control::attach_child(&child) {
            Ok(g) => Some(g),
            Err(reason) => {
                process_control::terminate_child(&mut child, None);
                return Err(WorkerError::new(
                    "PROCESS_GUARD_FAILED",
                    reason,
                    "Restart OwlogBrain.",
                    vec![],
                ));
            }
        };

        let pid = child.id();
        let stdin = child.stdin.take();
        let stdout = child.stdout.take().ok_or_else(|| {
            WorkerError::new(
                "PIPE_SETUP_FAILED",
                "Failed to attach worker stdout pipe.",
                "Restart OwlogBrain.",
                vec![],
            )
        })?;
        let stderr = child.stderr.take();

        let stderr_lines = Arc::new(Mutex::new(VecDeque::with_capacity(MAX_STDERR_LINES)));
        if let Some(err_pipe) = stderr {
            let sink = Arc::clone(&stderr_lines);
            std::thread::Builder::new()
                .name("owlog-worker-stderr".to_string())
                .spawn(move || {
                    let reader = BufReader::new(err_pipe);
                    for line in reader.lines().map_while(Result::ok) {
                        let clean = sanitize_diagnostic(&line);
                        if clean.is_empty() {
                            continue;
                        }
                        if let Ok(mut buf) = sink.lock() {
                            if buf.len() >= MAX_STDERR_LINES {
                                buf.pop_front();
                            }
                            buf.push_back(clean);
                        }
                    }
                })
                .ok();
        }

        let (tx, rx) = mpsc::channel();
        if let Err(err) = std::thread::Builder::new()
            .name("owlog-worker-stdout".to_string())
            .spawn(move || {
                let mut reader = BufReader::new(stdout);
                loop {
                    let item = read_response(&mut reader);
                    let stop = matches!(item, Err(ProtocolError::Eof) | Err(ProtocolError::Io(_)));
                    if tx.send(item).is_err() || stop {
                        break;
                    }
                }
            })
        {
            process_control::terminate_child(&mut child, guard);
            return Err(WorkerError::new(
                "THREAD_SPAWN_FAILED",
                format!("Failed to start RPC reader thread: {err}"),
                "Restart OwlogBrain.",
                vec![],
            ));
        }

        let mut worker = ActiveWorker {
            child,
            guard,
            stdin,
            responses: rx,
            stderr_lines,
            next_id: 1,
            pid,
        };

        // Mandatory protocol version handshake on startup.
        let init_val = match worker.call_raw(
            "system.initialize",
            json!({
                "protocol_version": PROTOCOL_VERSION,
                "client_name": "owlogbrain-desktop",
                "client_version": env!("CARGO_PKG_VERSION"),
            }),
            INIT_TIMEOUT,
        ) {
            Ok(v) => v,
            Err(err) => {
                worker.shutdown_gracefully();
                return Err(err);
            }
        };

        let init: InitializeResult = match serde_json::from_value(init_val) {
            Ok(parsed) => parsed,
            Err(err) => {
                let diags = worker.diagnostics();
                worker.shutdown_gracefully();
                return Err(WorkerError::new(
                    "HANDSHAKE_INVALID",
                    format!("Engine handshake returned invalid payload: {err}"),
                    "Re-stage the bundled OwlogBrain Python package.",
                    diags,
                ));
            }
        };

        if init.protocol_version != PROTOCOL_VERSION
            || !matches!(init.mode.as_str(), "read-only" | "approved-writes")
        {
            let diags = worker.diagnostics();
            worker.shutdown_gracefully();
            return Err(WorkerError::new(
                "PROTOCOL_MISMATCH",
                format!(
                    "Incompatible engine protocol '{}' or mode '{}'.",
                    init.protocol_version, init.mode
                ),
                "Update the bundled OwlogBrain runtime.",
                diags,
            ));
        }

        Ok(worker)
    }
}

impl Drop for WorkerSupervisor {
    fn drop(&mut self) {
        self.shutdown();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn staged_resources_dir() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources")
    }

    #[test]
    fn missing_runtime_returns_actionable_error() {
        let missing = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("nonexistent-resources");
        let rt = RuntimePaths::from_resources_dir(&missing, "test-missing");
        let sup = WorkerSupervisor::new(rt);
        let err: WorkerError = sup
            .call_typed::<Value>("system.version", json!({}), DEFAULT_TIMEOUT)
            .unwrap_err();
        assert_eq!(err.code, "RUNTIME_MISSING");
        assert!(!err.actionable_hint.is_empty());
    }

    #[test]
    fn bundled_python_handshake_version_health_agents_and_clean_shutdown() {
        let resources = staged_resources_dir();
        if !resources.join("owlog_worker.py").is_file() {
            panic!("Staged runtime missing at {:?}", resources);
        }

        // Poison PYTHONPATH to confirm isolated -I startup ignores host Python paths.
        std::env::set_var("PYTHONPATH", "/nonexistent/poisoned/path");

        let rt = RuntimePaths::from_resources_dir(&resources, "staged-test");
        let sup = WorkerSupervisor::new(rt);

        let ver: Value = sup
            .call_typed("system.version", json!({}), DEFAULT_TIMEOUT)
            .expect("system.version");
        assert_eq!(ver["python_version"], "3.13.18");
        assert_eq!(ver["protocol_version"], "1.0");
        assert_eq!(ver["mode"], "approved-writes");

        let health: Value = sup
            .call_typed("system.health", json!({}), DEFAULT_TIMEOUT)
            .expect("system.health");
        assert_eq!(health["status"], "ok");
        assert_eq!(health["fts5"], true);
        assert_eq!(health["fts5vocab"], true);

        let agents: Value = sup
            .call_typed("agents.status", json!({}), DEFAULT_TIMEOUT)
            .expect("agents.status");
        assert_eq!(agents["executed"], false);
        assert_eq!(agents["writes"], false);
        assert!(agents["agents"].as_array().is_some_and(|a| !a.is_empty()));

        let pid = sup.active_pid().expect("active worker pid");
        sup.shutdown();
        assert!(sup.active_pid().is_none());

        #[cfg(unix)]
        {
            // Verify zero orphan Python process remains after graceful shutdown.
            let alive = unsafe { libc::kill(pid as i32, 0) } == 0;
            assert!(!alive, "Orphan Python worker pid {pid} remained alive after shutdown");
        }

        #[cfg(windows)]
        {
            assert!(
                !windows_process_alive(pid),
                "Orphan Python worker pid {pid} remained alive after shutdown"
            );
        }
    }

    #[cfg(windows)]
    fn windows_process_alive(pid: u32) -> bool {
        use windows_sys::Win32::Foundation::CloseHandle;
        use windows_sys::Win32::System::Threading::{
            GetExitCodeProcess, OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION,
        };
        const STILL_ACTIVE: u32 = 259;
        unsafe {
            let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
            if handle.is_null() {
                return false;
            }
            let mut code: u32 = 0;
            let ok = GetExitCodeProcess(handle, &mut code);
            CloseHandle(handle);
            ok != 0 && code == STILL_ACTIVE
        }
    }

    #[test]
    fn timeout_terminates_hung_worker_without_orphan() {
        let resources = staged_resources_dir();
        let py_bin = if cfg!(windows) {
            resources.join("python").join("python.exe")
        } else {
            resources.join("python").join("bin").join("python3")
        };
        if !py_bin.is_file() {
            panic!("Staged Python missing at {:?}", py_bin);
        }

        // Create a temporary sleeping script that never replies to initialize.
        let tmp_script = std::env::temp_dir().join(format!(
            "owlog-hung-worker-test-{}.py",
            std::process::id()
        ));
        std::fs::write(&tmp_script, "import time\ntime.sleep(30)\n").unwrap();

        let sup = WorkerSupervisor::new(Ok(RuntimePaths {
            python_bin: py_bin,
            worker_script: tmp_script.clone(),
            source_label: "hung-test".to_string(),
        }));

        // Spawn directly via ActiveWorker to test short deadline termination cleanly.
        let mut cmd = Command::new(&sup.runtime.as_ref().unwrap().python_bin);
        cmd.arg("-I")
            .arg("-B")
            .arg("-u")
            .arg(&tmp_script)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        process_control::configure_command(&mut cmd);
        let mut child = cmd.spawn().unwrap();
        let pid = child.id();
        let guard = process_control::attach_child(&child).ok();
        let stdin = child.stdin.take();
        let (_tx, rx) = mpsc::channel();
        let mut active = ActiveWorker {
            child,
            guard,
            stdin,
            responses: rx,
            stderr_lines: Arc::new(Mutex::new(VecDeque::new())),
            next_id: 1,
            pid,
        };
        let err = active
            .call_raw("system.version", json!({}), Duration::from_millis(200))
            .unwrap_err();
        assert_eq!(err.code, "IPC_TIMEOUT");
        active.shutdown_gracefully();

        let _ = std::fs::remove_file(&tmp_script);

        #[cfg(unix)]
        {
            let alive = unsafe { libc::kill(pid as i32, 0) } == 0;
            assert!(!alive, "Hung worker pid {pid} survived timeout termination");
        }

        #[cfg(windows)]
        {
            assert!(
                !windows_process_alive(pid),
                "Hung worker pid {pid} survived timeout termination"
            );
        }
    }

    #[test]
    fn cancel_active_online_is_noop_when_idle_or_non_cancellable() {
        let missing = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("nonexistent-resources");
        let sup = WorkerSupervisor::new(RuntimePaths::from_resources_dir(&missing, "test-cancel"));
        assert!(!sup.cancel_active_online());
    }

    #[test]
    fn warm_up_reuses_single_worker_and_blocks_post_shutdown_spawn() {
        let resources = staged_resources_dir();
        let rt = RuntimePaths::from_resources_dir(&resources, "warmup-test");
        let sup = WorkerSupervisor::new(rt);

        sup.warm_up();
        let first_pid = sup.active_pid().expect("warm_up should initialize worker");

        // Second warm_up and subsequent RPC must reuse the exact same worker PID (no duplicates).
        sup.warm_up();
        assert_eq!(sup.active_pid(), Some(first_pid));

        let ver: Value = sup
            .call_typed("system.version", json!({}), DEFAULT_TIMEOUT)
            .expect("system.version after warm_up");
        assert_eq!(ver["protocol_version"], "1.0");
        assert_eq!(sup.active_pid(), Some(first_pid));

        // After shutdown, neither warm_up nor RPC may spawn a new worker.
        sup.shutdown();
        assert!(sup.active_pid().is_none());
        sup.warm_up();
        assert!(sup.active_pid().is_none());

        let err = sup
            .call_typed::<Value>("system.version", json!({}), DEFAULT_TIMEOUT)
            .unwrap_err();
        assert_eq!(err.code, "WORKER_SHUTTING_DOWN");
        assert!(sup.active_pid().is_none());
    }
}
