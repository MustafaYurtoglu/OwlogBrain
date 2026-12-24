//! Platform-specific child process containment and cleanup.
//!
//! - Unix / macOS: places the Python worker in its own process group (`setpgid`)
//!   and escalates SIGTERM -> SIGKILL to the process group on termination.
//! - Windows: assigns the Python worker to a Win32 Job Object configured with
//!   `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` (compiled behind `#[cfg(windows)]`;
//!   native Windows verification remains pending in a future cross-platform pass).

use std::process::{Child, Command};
use std::time::{Duration, Instant};

#[cfg(unix)]
pub struct ProcessGuard {
    pgid: i32,
}

#[cfg(unix)]
pub fn configure_command(cmd: &mut Command) {
    use std::os::unix::process::CommandExt;

    // Put the worker in its own process group so termination cleans up any descendant helper.
    unsafe {
        cmd.pre_exec(|| {
            if libc::setpgid(0, 0) != 0 {
                return Err(std::io::Error::last_os_error());
            }
            Ok(())
        });
    }
}

#[cfg(unix)]
pub fn attach_child(child: &Child) -> Result<ProcessGuard, String> {
    Ok(ProcessGuard {
        pgid: child.id() as i32,
    })
}

#[cfg(unix)]
pub fn terminate_child(child: &mut Child, guard: Option<ProcessGuard>) {
    let pgid = guard.map(|g| g.pgid).unwrap_or(child.id() as i32);

    if let Ok(Some(_)) = child.try_wait() {
        return;
    }

    // Escalate gracefully: SIGTERM to process group, wait briefly, then SIGKILL.
    unsafe {
        libc::killpg(pgid, libc::SIGTERM);
    }
    let deadline = Instant::now() + Duration::from_millis(1200);
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(25));
    }

    unsafe {
        libc::killpg(pgid, libc::SIGKILL);
    }
    let _ = child.kill();
    let _ = child.wait();
}

#[cfg(unix)]
pub fn signal_cancel_pid(pid: u32) {
    if let Ok(pgid) = i32::try_from(pid) {
        if pgid > 0 {
            unsafe {
                libc::killpg(pgid, libc::SIGTERM);
            }
        }
    }
}

#[cfg(windows)]
pub struct ProcessGuard {
    job_handle: windows_sys::Win32::Foundation::HANDLE,
}

#[cfg(windows)]
unsafe impl Send for ProcessGuard {}

#[cfg(windows)]
impl Drop for ProcessGuard {
    fn drop(&mut self) {
        if !self.job_handle.is_null() {
            unsafe {
                windows_sys::Win32::Foundation::CloseHandle(self.job_handle);
            }
        }
    }
}

#[cfg(windows)]
pub fn configure_command(cmd: &mut Command) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW);
}

#[cfg(windows)]
pub fn attach_child(child: &Child) -> Result<ProcessGuard, String> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return Err("Failed to create Windows Job Object.".to_string());
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        let ok_info = SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        if ok_info == 0 {
            CloseHandle(job);
            return Err("Failed to configure Windows Job Object limits.".to_string());
        }
        let proc_handle = child.as_raw_handle() as windows_sys::Win32::Foundation::HANDLE;
        if AssignProcessToJobObject(job, proc_handle) == 0 {
            CloseHandle(job);
            return Err("Failed to assign Python worker to Windows Job Object.".to_string());
        }
        Ok(ProcessGuard { job_handle: job })
    }
}

#[cfg(windows)]
pub fn terminate_child(child: &mut Child, guard: Option<ProcessGuard>) {
    if let Ok(Some(_)) = child.try_wait() {
        drop(guard);
        return;
    }
    let _ = child.kill();
    let _ = child.wait();
    // Dropping the Job Object closes the handle, terminating any remaining child tree.
    drop(guard);
}

#[cfg(windows)]
pub fn signal_cancel_pid(pid: u32) {
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::Threading::{OpenProcess, TerminateProcess, PROCESS_TERMINATE};

    if pid == 0 {
        return;
    }
    unsafe {
        let handle = OpenProcess(PROCESS_TERMINATE, 0, pid);
        if !handle.is_null() {
            TerminateProcess(handle, 1);
            CloseHandle(handle);
        }
    }
}
