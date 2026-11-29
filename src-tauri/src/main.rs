#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod sidecar;
mod updater;

use serde::Serialize;
use sidecar::{spawn_engine_sidecar, wait_until_engine_ready, ManagedDesktopState};
use std::path::PathBuf;
use std::process::Command;
use std::time::Duration;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, State, WindowEvent};
use updater::{
    check_for_app_update, download_app_update, get_app_version, install_downloaded_update,
    ManagedUpdaterState,
};

#[derive(Serialize)]
struct EngineConnectionInfo {
    base_url: String,
    token: String,
}

#[tauri::command]
fn get_engine_connection(state: State<'_, ManagedDesktopState>) -> EngineConnectionInfo {
    EngineConnectionInfo {
        base_url: state.base_url.clone(),
        token: state.ipc_token.clone(),
    }
}

#[tauri::command]
fn set_minimize_to_tray(enabled: bool, state: State<'_, ManagedDesktopState>) {
    state.set_minimize_to_tray(enabled);
}

#[tauri::command]
fn open_data_folder(path: String) -> Result<(), String> {
    let target = PathBuf::from(&path);
    if !target.exists() {
        return Err("Diretório de dados não encontrado.".to_string());
    }
    #[cfg(target_os = "windows")]
    {
        Command::new("explorer")
            .arg(&target)
            .spawn()
            .map_err(|e| format!("Não foi possível abrir o Explorer: {e}"))?;
    }
    Ok(())
}

#[tauri::command]
fn start_local_ollama() -> Result<String, String> {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;

        if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
            let ollama_dir = PathBuf::from(&local_app_data)
                .join("Programs")
                .join("Ollama");

            // 1. Prefer the official Ollama Desktop tray app (starts daemon cleanly in tray)
            let tray_app = ollama_dir.join("ollama app.exe");
            if tray_app.exists() {
                Command::new(&tray_app)
                    .spawn()
                    .map_err(|e| format!("Não foi possível abrir o Ollama: {e}"))?;
                return Ok("Aplicativo Ollama iniciado na bandeja do Windows.".to_string());
            }

            // 2. Fallback to bundled ollama.exe serve (hidden console)
            let cli_exe = ollama_dir.join("ollama.exe");
            if cli_exe.exists() {
                Command::new(&cli_exe)
                    .arg("serve")
                    .creation_flags(CREATE_NO_WINDOW)
                    .spawn()
                    .map_err(|e| format!("Não foi possível iniciar o serviço do Ollama: {e}"))?;
                return Ok("Serviço 'ollama serve' iniciado em segundo plano.".to_string());
            }
        }

        // 3. Final fallback: ollama in PATH
        match Command::new("ollama")
            .arg("serve")
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()
        {
            Ok(_) => Ok("Serviço 'ollama serve' iniciado em segundo plano.".to_string()),
            Err(_) => Err(
                "Ollama não encontrado neste computador. Clique em 'Instalar Ollama e Baixar Modelos Agora' primeiro."
                    .to_string(),
            ),
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        Command::new("ollama")
            .arg("serve")
            .spawn()
            .map_err(|e| format!("Não foi possível iniciar o Ollama: {e}"))?;
        Ok("Serviço do Ollama iniciado.".to_string())
    }
}

#[tauri::command]
fn install_local_ollama() -> Result<(), String> {
    #[cfg(target_os = "windows")]
    {
        let script = r#"
$ErrorActionPreference = 'Continue'
Write-Host '=== Backend Cognitive Lab: Setup do Ollama Local ===' -ForegroundColor Cyan
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Host '[1/3] Instalando Ollama via winget...' -ForegroundColor Yellow
  winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
  $ollamaDir = Join-Path $env:LOCALAPPDATA 'Programs\Ollama'
  if (Test-Path $ollamaDir) { $env:Path = "$ollamaDir;$env:Path" }
} else {
  Write-Host '[1/3] Ollama ja instalado.' -ForegroundColor Green
}
Write-Host '[2/3] Iniciando servico do Ollama...' -ForegroundColor Cyan
Start-Process ollama -ArgumentList 'serve' -WindowStyle Hidden -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Write-Host '[3/3] Baixando modelos bge-m3 (~560 MB) e qwen3:8b (~5.2 GB)...' -ForegroundColor Cyan
ollama pull bge-m3
ollama pull qwen3:8b
Write-Host 'Concluido! Volte ao aplicativo e clique em Testar Ollama.' -ForegroundColor Green
"#;
        Command::new("powershell.exe")
            .args(["-NoExit", "-ExecutionPolicy", "Bypass", "-Command", script])
            .spawn()
            .map_err(|e| format!("Não foi possível iniciar o PowerShell: {e}"))?;
    }
    Ok(())
}

#[tauri::command]
fn write_text_file(path: String, contents: String) -> Result<(), String> {
    std::fs::write(&path, contents.as_bytes())
        .map_err(|e| format!("Falha ao gravar arquivo em '{path}': {e}"))
}

#[tauri::command]
fn read_text_file(path: String) -> Result<String, String> {
    std::fs::read_to_string(&path)
        .map_err(|e| format!("Falha ao ler arquivo em '{path}': {e}"))
}

fn restore_and_focus_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.unminimize();
        let _ = win.set_focus();
    }
}

fn setup_system_tray(app: &AppHandle) -> tauri::Result<()> {
    let open_item = MenuItem::with_id(
        app,
        "tray_open",
        "Abrir Backend Cognitive Lab",
        true,
        None::<&str>,
    )?;
    let review_item = MenuItem::with_id(
        app,
        "tray_review",
        "Ir para Revisão Diária (FSRS)",
        true,
        None::<&str>,
    )?;
    let sep = PredefinedMenuItem::separator(app)?;
    let quit_item = MenuItem::with_id(
        app,
        "tray_quit",
        "Sair Completamente",
        true,
        None::<&str>,
    )?;

    let menu = Menu::with_items(app, &[&open_item, &review_item, &sep, &quit_item])?;

    let mut builder = TrayIconBuilder::new()
        .tooltip("Backend Cognitive Lab")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app_handle, event| match event.id.as_ref() {
            "tray_open" => {
                restore_and_focus_main_window(app_handle);
            }
            "tray_review" => {
                restore_and_focus_main_window(app_handle);
                if let Some(win) = app_handle.get_webview_window("main") {
                    let _ = win.eval("window.location.assign('/review/');");
                }
            }
            "tray_quit" => {
                if let Some(st) = app_handle.try_state::<ManagedDesktopState>() {
                    st.mark_quitting();
                    st.shutdown_sidecar();
                }
                app_handle.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                restore_and_focus_main_window(tray.app_handle());
            }
        });

    if let Some(default_icon) = app.default_window_icon().cloned() {
        builder = builder.icon(default_icon);
    }

    builder.build(app)?;
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            restore_and_focus_main_window(app);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            let handle = app.handle().clone();
            let (desktop_state, port) = spawn_engine_sidecar(&handle)
                .map_err(|err| std::io::Error::new(std::io::ErrorKind::Other, err))?;

            app.manage(desktop_state);
            app.manage(ManagedUpdaterState::default());
            setup_system_tray(&handle)?;

            let reveal_handle = handle.clone();
            std::thread::spawn(move || {
                let _ = wait_until_engine_ready(port, Duration::from_secs(10));
                restore_and_focus_main_window(&reveal_handle);
            });

            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() != "main" {
                return;
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                let app_handle = window.app_handle();
                if let Some(st) = app_handle.try_state::<ManagedDesktopState>() {
                    if !st.is_quitting() && st.should_minimize_to_tray() {
                        api.prevent_close();
                        let _ = window.hide();
                        return;
                    }
                    st.mark_quitting();
                    st.shutdown_sidecar();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_engine_connection,
            set_minimize_to_tray,
            open_data_folder,
            start_local_ollama,
            install_local_ollama,
            write_text_file,
            read_text_file,
            get_app_version,
            check_for_app_update,
            download_app_update,
            install_downloaded_update,
        ])
        .build(tauri::generate_context!())
        .expect("Erro ao inicializar aplicativo nativo Backend Cognitive Lab");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(st) = app_handle.try_state::<ManagedDesktopState>() {
                st.mark_quitting();
                st.shutdown_sidecar();
            }
        }
    });
}
