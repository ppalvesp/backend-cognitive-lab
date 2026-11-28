use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::Manager;

#[cfg(windows)]
use std::os::windows::io::AsRawHandle;
#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[cfg(windows)]
struct WindowsJobGuard(usize);

#[cfg(windows)]
impl WindowsJobGuard {
    fn create_kill_on_close() -> Option<Self> {
        use windows_sys::Win32::Foundation::HANDLE;
        use windows_sys::Win32::System::JobObjects::{
            CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        };

        unsafe {
            let job: HANDLE = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return None;
            }

            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;

            let ok = SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const std::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            if ok == 0 {
                windows_sys::Win32::Foundation::CloseHandle(job);
                return None;
            }
            Some(Self(job as usize))
        }
    }

    fn assign_child(&self, child: &Child) {
        use windows_sys::Win32::Foundation::HANDLE;
        use windows_sys::Win32::System::JobObjects::AssignProcessToJobObject;

        let job = self.0 as HANDLE;
        let proc_handle = child.as_raw_handle() as usize as HANDLE;
        unsafe {
            let _ = AssignProcessToJobObject(job, proc_handle);
        }
    }
}

#[cfg(windows)]
impl Drop for WindowsJobGuard {
    fn drop(&mut self) {
        if self.0 != 0 {
            unsafe {
                let _ = windows_sys::Win32::Foundation::CloseHandle(
                    self.0 as windows_sys::Win32::Foundation::HANDLE,
                );
            }
            self.0 = 0;
        }
    }
}

pub struct ManagedDesktopState {
    pub base_url: String,
    pub ipc_token: String,
    child: Mutex<Option<Child>>,
    #[cfg(windows)]
    job: Mutex<Option<WindowsJobGuard>>,
    minimize_to_tray: AtomicBool,
    quitting: AtomicBool,
}

impl ManagedDesktopState {
    pub fn should_minimize_to_tray(&self) -> bool {
        self.minimize_to_tray.load(Ordering::Relaxed)
    }

    pub fn set_minimize_to_tray(&self, enabled: bool) {
        self.minimize_to_tray.store(enabled, Ordering::Relaxed);
    }

    pub fn is_quitting(&self) -> bool {
        self.quitting.load(Ordering::Relaxed)
    }

    pub fn mark_quitting(&self) {
        self.quitting.store(true, Ordering::Relaxed);
    }

    pub fn shutdown_sidecar(&self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut proc) = guard.take() {
                let _ = proc.kill();
                let _ = proc.wait();
            }
        }
        #[cfg(windows)]
        if let Ok(mut job_guard) = self.job.lock() {
            let _ = job_guard.take();
        }
    }
}

fn generate_ipc_token() -> String {
    let mut bytes = [0u8; 24];
    let _ = getrandom::getrandom(&mut bytes);
    let mut out = String::with_capacity(48);
    for b in bytes {
        out.push_str(&format!("{:02x}", b));
    }
    out
}

fn allocate_ephemeral_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("Falha ao alocar porta loopback: {e}"))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("Falha ao ler porta loopback: {e}"))?
        .port();
    drop(listener);
    Ok(port)
}

fn read_initial_tray_preference() -> bool {
    let local_app_data = std::env::var("LOCALAPPDATA").ok();
    let base = match local_app_data {
        Some(dir) => PathBuf::from(dir).join("BackendCognitiveLab"),
        None => return false,
    };
    let cfg_file = base.join("config.json");
    let Ok(raw) = std::fs::read_to_string(cfg_file) else {
        return false;
    };
    let Ok(parsed) = serde_json::from_str::<serde_json::Value>(&raw) else {
        return false;
    };
    parsed
        .get("minimize_to_tray")
        .and_then(|v| v.as_bool())
        .unwrap_or(false)
}

fn resolve_engine_executable(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let mut candidates: Vec<PathBuf> = Vec::new();

    if let Ok(res_dir) = app.path().resource_dir() {
        candidates.push(res_dir.join("bcl-engine").join("bcl-engine.exe"));
    }

    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(exe_dir) = exe_path.parent() {
            candidates.push(exe_dir.join("bcl-engine").join("bcl-engine.exe"));
            candidates.push(
                exe_dir
                    .join("resources")
                    .join("bcl-engine")
                    .join("bcl-engine.exe"),
            );
            // Workspace dev/release target fallback (../../apps/api/dist/bcl-engine/bcl-engine.exe)
            if let Some(repo_root) = exe_dir.ancestors().nth(3) {
                candidates.push(
                    repo_root
                        .join("apps")
                        .join("api")
                        .join("dist")
                        .join("bcl-engine")
                        .join("bcl-engine.exe"),
                );
            }
        }
    }

    for candidate in &candidates {
        if candidate.exists() {
            return Ok(candidate.clone());
        }
    }

    Err(format!(
        "Executável bcl-engine.exe não encontrado. Caminhos verificados: {:?}",
        candidates
    ))
}

fn probe_engine_health(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(250)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    let req = format!(
        "GET /health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut resp = String::new();
    if stream.read_to_string(&mut resp).is_err() {
        return false;
    }
    resp.starts_with("HTTP/1.1 200") || resp.starts_with("HTTP/1.0 200")
}

pub fn wait_until_engine_ready(port: u16, max_wait: Duration) -> bool {
    let deadline = Instant::now() + max_wait;
    while Instant::now() < deadline {
        if probe_engine_health(port) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(120));
    }
    false
}

pub fn spawn_engine_sidecar(app: &tauri::AppHandle) -> Result<(ManagedDesktopState, u16), String> {
    let engine_exe = resolve_engine_executable(app)?;
    let engine_dir: &Path = engine_exe
        .parent()
        .ok_or_else(|| "Diretório pai inválido para bcl-engine.exe".to_string())?;

    let port = allocate_ephemeral_port()?;
    let ipc_token = generate_ipc_token();
    let parent_pid = std::process::id();

    let mut cmd = Command::new(&engine_exe);
    cmd.current_dir(engine_dir)
        .args([
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
            "--parent-pid",
            &parent_pid.to_string(),
            "--ipc-token",
            &ipc_token,
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let child = cmd
        .spawn()
        .map_err(|e| format!("Falha ao iniciar bcl-engine.exe: {e}"))?;

    #[cfg(windows)]
    let job_guard = {
        let guard = WindowsJobGuard::create_kill_on_close();
        if let Some(ref g) = guard {
            g.assign_child(&child);
        }
        guard
    };

    let state = ManagedDesktopState {
        base_url: format!("http://127.0.0.1:{port}"),
        ipc_token,
        child: Mutex::new(Some(child)),
        #[cfg(windows)]
        job: Mutex::new(job_guard),
        minimize_to_tray: AtomicBool::new(read_initial_tray_preference()),
        quitting: AtomicBool::new(false),
    };

    Ok((state, port))
}
