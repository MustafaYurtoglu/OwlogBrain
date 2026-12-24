//! OwlogBrain Phase 11.5.1 Tauri v2 desktop shell with approval-gated actions.

mod approval;
mod commands;
mod process_control;
mod protocol;
mod worker;

use approval::ApprovalManager;
use std::path::PathBuf;
use tauri::Manager;
use worker::{RuntimePaths, WorkerError, WorkerSupervisor};

fn resolve_bundled_runtime(app: &tauri::App) -> Result<RuntimePaths, WorkerError> {
    // 1. Packaged .app / installed bundle resource directory (production & local .app build)
    if let Ok(resource_dir) = app.path().resource_dir() {
        let nested = resource_dir.join("resources");
        if let Ok(found) = RuntimePaths::from_resources_dir(&nested, "bundled-app-resources") {
            return Ok(found);
        }
        if let Ok(found) = RuntimePaths::from_resources_dir(&resource_dir, "bundled-app-resources") {
            return Ok(found);
        }
    }

    // 2. Local development staged directory (`desktop/src-tauri/resources/`)
    let dev_resources = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources");
    RuntimePaths::from_resources_dir(&dev_resources, "staged-dev-resources")
}

#[cfg(windows)]
fn apply_windows_webview_memory_level(window: &tauri::WebviewWindow, low_memory: bool) {
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        ICoreWebView2_19, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW,
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
    };
    use windows_core::Interface;

    let _ = window.with_webview(move |webview| unsafe {
        if let Ok(core) = webview.controller().CoreWebView2() {
            if let Ok(wv19) = core.cast::<ICoreWebView2_19>() {
                let level = if low_memory {
                    COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW
                } else {
                    COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL
                };
                let _ = wv19.SetMemoryUsageTargetLevel(level);
            }
        }
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let runtime = resolve_bundled_runtime(app);
            app.manage(WorkerSupervisor::new(runtime));
            app.manage(ApprovalManager::new());

            // Pre-spawn and handshake the bundled Python worker in parallel with WebView startup.
            let warmup_handle = app.handle().clone();
            let _ = std::thread::Builder::new()
                .name("owlog-worker-warmup".to_string())
                .spawn(move || {
                    warmup_handle.state::<WorkerSupervisor>().warm_up();
                });

            Ok(())
        })
        .on_window_event(|window, event| {
            #[cfg(windows)]
            if window.label() == "main" {
                if let tauri::WindowEvent::Focused(focused) = event {
                    if let Some(wv) = window.app_handle().get_webview_window("main") {
                        apply_windows_webview_memory_level(&wv, !focused);
                    }
                }
            }
            #[cfg(not(windows))]
            let _ = (window, event);
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_desktop_snapshot,
            commands::restart_engine,
            commands::cancel_online_operation,
            commands::list_projects,
            commands::get_project_agents,
            commands::list_memories,
            commands::recall_memories,
            commands::get_checkpoints,
            commands::run_offline_discovery,
            commands::get_launch_preview_options,
            commands::pick_project_folder,
            commands::preview_project_enrollment,
            commands::cancel_enrollment_preview,
            commands::confirm_project_enrollment,
            commands::open_registered_project_folder,
            commands::cancel_approval,
            commands::preview_memory_save,
            commands::confirm_memory_save,
            commands::preview_checkpoint_save,
            commands::confirm_checkpoint_save,
            commands::get_checkpoint_detail,
            commands::preview_agent_integration,
            commands::confirm_agent_integration,
            commands::preview_hook_change,
            commands::confirm_hook_change,
            commands::preview_online_discovery,
            commands::run_online_discovery,
            commands::get_mcp_overview,
            commands::preview_mcp_inspect,
            commands::run_mcp_inspect,
            commands::preview_repo_inspect,
            commands::run_repo_inspect,
            commands::list_project_skills,
            commands::verify_project_skills,
            commands::preview_skill_quarantine,
            commands::run_skill_quarantine,
            commands::inspect_quarantined_skill,
            commands::confirm_skill_install,
            commands::preview_skill_manage,
            commands::confirm_skill_manage,
        ])
        .build(tauri::generate_context!())
        .expect("error while building OwlogBrain desktop shell");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::Exit | tauri::RunEvent::ExitRequested { .. }) {
            if let Some(supervisor) = app_handle.try_state::<WorkerSupervisor>() {
                supervisor.shutdown();
            }
        }
    });
}
