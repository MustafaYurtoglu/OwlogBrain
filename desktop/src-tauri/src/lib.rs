//! OwlogBrain Phase 11.3 Tauri v2 desktop foundation.

mod commands;
mod process_control;
mod protocol;
mod worker;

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

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let runtime = resolve_bundled_runtime(app);
            app.manage(WorkerSupervisor::new(runtime));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_desktop_snapshot,
            commands::restart_engine,
            commands::list_projects,
            commands::get_project_agents,
            commands::list_memories,
            commands::recall_memories,
            commands::get_checkpoints,
            commands::run_offline_discovery,
            commands::get_launch_preview_options,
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
