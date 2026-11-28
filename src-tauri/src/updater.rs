use crate::sidecar::ManagedDesktopState;
use serde::Serialize;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, State};
use tauri_plugin_updater::{Update, UpdaterExt};

pub struct ManagedUpdaterState {
    pending_update: Mutex<Option<Update>>,
    downloaded_package: Mutex<Option<(String, Vec<u8>)>>,
}

impl Default for ManagedUpdaterState {
    fn default() -> Self {
        Self {
            pending_update: Mutex::new(None),
            downloaded_package: Mutex::new(None),
        }
    }
}

#[derive(Serialize)]
pub struct UpdateCheckInfo {
    pub available: bool,
    pub current_version: String,
    pub version: Option<String>,
    pub notes: Option<String>,
    pub pub_date: Option<String>,
    pub already_downloaded: bool,
}

#[derive(Clone, Serialize)]
pub struct UpdateProgressPayload {
    pub downloaded_bytes: u64,
    pub total_bytes: Option<u64>,
    pub percent: Option<u8>,
}

#[derive(Serialize)]
pub struct DownloadCompleteInfo {
    pub version: String,
    pub size_bytes: u64,
}

#[tauri::command]
pub fn get_app_version(app: AppHandle) -> String {
    app.package_info().version.to_string()
}

/// Step 1: Check GitHub Releases (latest.json) ONLY — never downloads binaries automatically.
#[tauri::command]
pub async fn check_for_app_update(
    manual: Option<bool>,
    app: AppHandle,
    updater_state: State<'_, ManagedUpdaterState>,
) -> Result<UpdateCheckInfo, String> {
    let current_version = app.package_info().version.to_string();
    let is_manual = manual.unwrap_or(false);

    let updater = app
        .updater()
        .map_err(|e| format!("Não foi possível iniciar o verificador de atualizações: {e}"))?;

    match updater.check().await {
        Ok(Some(update)) => {
            let next_version = update.version.clone();
            let notes = update.body.clone();
            let pub_date = update.date.map(|d| d.to_string());

            let mut already_downloaded = false;
            if let Ok(mut dl_guard) = updater_state.downloaded_package.lock() {
                if let Some((ref cached_ver, _)) = *dl_guard {
                    if cached_ver == &next_version {
                        already_downloaded = true;
                    } else {
                        *dl_guard = None;
                    }
                }
            }

            if let Ok(mut pending_guard) = updater_state.pending_update.lock() {
                *pending_guard = Some(update);
            }

            Ok(UpdateCheckInfo {
                available: true,
                current_version,
                version: Some(next_version),
                notes,
                pub_date,
                already_downloaded,
            })
        }
        Ok(None) => {
            if let Ok(mut pending_guard) = updater_state.pending_update.lock() {
                *pending_guard = None;
            }
            Ok(UpdateCheckInfo {
                available: false,
                current_version,
                version: None,
                notes: None,
                pub_date: None,
                already_downloaded: false,
            })
        }
        Err(err) => {
            let msg = err.to_string();
            // Before the first release exists on GitHub (404 on latest.json) or when offline on boot
            let no_release_yet = msg.contains("404")
                || msg.to_lowercase().contains("release")
                || msg.to_lowercase().contains("valid release");
            if !is_manual || no_release_yet {
                return Ok(UpdateCheckInfo {
                    available: false,
                    current_version,
                    version: None,
                    notes: None,
                    pub_date: None,
                    already_downloaded: false,
                });
            }
            Err(format!("Falha ao consultar atualizações no GitHub: {msg}"))
        }
    }
}

/// Step 2: Executed ONLY after explicit user approval to download the signed update package.
#[tauri::command]
pub async fn download_app_update(
    app: AppHandle,
    updater_state: State<'_, ManagedUpdaterState>,
) -> Result<DownloadCompleteInfo, String> {
    let update = updater_state
        .pending_update
        .lock()
        .map_err(|_| "Estado interno de atualização indisponível.".to_string())?
        .clone()
        .ok_or_else(|| {
            "Nenhuma atualização pendente encontrada. Verifique atualizações primeiro.".to_string()
        })?;

    let target_version = update.version.clone();

    if let Ok(dl_guard) = updater_state.downloaded_package.lock() {
        if let Some((ref cached_ver, ref cached_bytes)) = *dl_guard {
            if cached_ver == &target_version {
                return Ok(DownloadCompleteInfo {
                    version: target_version,
                    size_bytes: cached_bytes.len() as u64,
                });
            }
        }
    }

    let mut downloaded: u64 = 0;
    let emit_handle = app.clone();

    let bytes = update
        .download(
            move |chunk_len, content_len| {
                downloaded += chunk_len as u64;
                let percent = content_len
                    .filter(|&total| total > 0)
                    .map(|total| {
                        ((downloaded as f64 / total as f64) * 100.0)
                            .min(100.0)
                            .round() as u8
                    });
                let _ = emit_handle.emit(
                    "bcl://update-progress",
                    UpdateProgressPayload {
                        downloaded_bytes: downloaded,
                        total_bytes: content_len,
                        percent,
                    },
                );
            },
            || {},
        )
        .await
        .map_err(|e| format!("Erro ao baixar ou validar assinatura criptográfica: {e}"))?;

    let size_bytes = bytes.len() as u64;
    if let Ok(mut dl_guard) = updater_state.downloaded_package.lock() {
        *dl_guard = Some((target_version.clone(), bytes));
    }

    Ok(DownloadCompleteInfo {
        version: target_version,
        size_bytes,
    })
}

/// Step 3: Executed ONLY after explicit user approval to install & restart.
/// Shuts down bcl-engine.exe cleanly first so no DLL/EXE files are locked during NSIS replacement.
#[tauri::command]
pub async fn install_downloaded_update(
    app: AppHandle,
    desktop_state: State<'_, ManagedDesktopState>,
    updater_state: State<'_, ManagedUpdaterState>,
) -> Result<(), String> {
    let update = updater_state
        .pending_update
        .lock()
        .map_err(|_| "Estado interno de atualização indisponível.".to_string())?
        .take()
        .ok_or_else(|| "Nenhuma atualização pronta para instalação.".to_string())?;

    let (cached_ver, bytes) = updater_state
        .downloaded_package
        .lock()
        .map_err(|_| "Pacote de atualização indisponível.".to_string())?
        .take()
        .ok_or_else(|| {
            "O pacote de atualização ainda não foi baixado. Autorize o download primeiro."
                .to_string()
        })?;

    if cached_ver != update.version {
        return Err("Versão baixada diverge da atualização selecionada; baixe novamente.".to_string());
    }

    // Release all file handles in bcl-engine/ before launching NSIS /UPDATE
    desktop_state.mark_quitting();
    desktop_state.shutdown_sidecar();

    update
        .install(bytes)
        .map_err(|e| format!("Falha ao aplicar atualização NSIS: {e}"))?;

    app.restart();
}
