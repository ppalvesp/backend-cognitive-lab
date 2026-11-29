"use client";

export interface DesktopEngineConnection {
  baseUrl: string;
  token: string;
}

interface RawTauriEngineConnection {
  base_url: string;
  token: string;
}

interface RawUpdateCheckInfo {
  available: boolean;
  current_version: string;
  version: string | null;
  notes: string | null;
  pub_date: string | null;
  already_downloaded: boolean;
}

interface RawUpdateProgressPayload {
  downloaded_bytes: number;
  total_bytes: number | null;
  percent: number | null;
}

interface RawDownloadCompleteInfo {
  version: string;
  size_bytes: number;
}

export interface AppUpdateCheckResult {
  available: boolean;
  currentVersion: string;
  version: string | null;
  notes: string | null;
  pubDate: string | null;
  alreadyDownloaded: boolean;
}

export interface AppUpdateProgress {
  downloadedBytes: number;
  totalBytes: number | null;
  percent: number | null;
}

export interface AppUpdateDownloadResult {
  version: string;
  sizeBytes: number;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

export function isTauriDesktop(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.__TAURI_INTERNALS__ !== "undefined"
  );
}

let cachedConnectionPromise: Promise<DesktopEngineConnection | null> | null =
  null;

export function getDesktopEngineConnection(): Promise<DesktopEngineConnection | null> {
  if (!isTauriDesktop()) {
    return Promise.resolve(null);
  }
  if (!cachedConnectionPromise) {
    cachedConnectionPromise = import("@tauri-apps/api/core")
      .then(({ invoke }) =>
        invoke<RawTauriEngineConnection>("get_engine_connection")
      )
      .then((res) => ({
        baseUrl: res.base_url.replace(/\/+$/, ""),
        token: res.token,
      }))
      .catch(() => {
        cachedConnectionPromise = null;
        return null;
      });
  }
  return cachedConnectionPromise;
}

export async function getDesktopAppVersion(): Promise<string | null> {
  if (!isTauriDesktop()) return null;
  try {
    const { invoke } = await import("@tauri-apps/api/core");
    return await invoke<string>("get_app_version");
  } catch {
    return null;
  }
}

export async function checkForAppUpdate(
  manual = false
): Promise<AppUpdateCheckResult | null> {
  if (!isTauriDesktop()) return null;
  const { invoke } = await import("@tauri-apps/api/core");
  const raw = await invoke<RawUpdateCheckInfo>("check_for_app_update", {
    manual,
  });
  const mapped: AppUpdateCheckResult = {
    available: raw.available,
    currentVersion: raw.current_version,
    version: raw.version,
    notes: raw.notes,
    pubDate: raw.pub_date,
    alreadyDownloaded: raw.already_downloaded,
  };
  if (manual && mapped.available && typeof window !== "undefined") {
    window.dispatchEvent(
      new CustomEvent<AppUpdateCheckResult>("bcl:update-available", {
        detail: mapped,
      })
    );
  }
  return mapped;
}

export async function downloadAuthorizedAppUpdate(
  onProgress?: (progress: AppUpdateProgress) => void
): Promise<AppUpdateDownloadResult> {
  if (!isTauriDesktop()) {
    throw new Error("Atualizações nativas disponíveis apenas no aplicativo Windows.");
  }
  const [{ invoke }, { listen }] = await Promise.all([
    import("@tauri-apps/api/core"),
    import("@tauri-apps/api/event"),
  ]);

  const unlisten = await listen<RawUpdateProgressPayload>(
    "bcl://update-progress",
    (event) => {
      onProgress?.({
        downloadedBytes: event.payload.downloaded_bytes,
        totalBytes: event.payload.total_bytes,
        percent: event.payload.percent,
      });
    }
  );

  try {
    const res = await invoke<RawDownloadCompleteInfo>("download_app_update");
    return {
      version: res.version,
      sizeBytes: res.size_bytes,
    };
  } finally {
    unlisten();
  }
}

export async function installAuthorizedAppUpdate(): Promise<void> {
  if (!isTauriDesktop()) {
    throw new Error("Atualizações nativas disponíveis apenas no aplicativo Windows.");
  }
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("install_downloaded_update");
}

export async function openExternalUrl(url: string): Promise<void> {
  if (isTauriDesktop()) {
    try {
      const { openUrl } = await import("@tauri-apps/plugin-opener");
      await openUrl(url);
      return;
    } catch {
      // Fall through to standard browser open
    }
  }
  if (typeof window !== "undefined") {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

export async function openLocalDataFolder(path: string): Promise<void> {
  if (!isTauriDesktop()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("open_data_folder", { path });
}

export async function startLocalOllamaViaShell(): Promise<string> {
  if (!isTauriDesktop()) {
    throw new Error(
      "Iniciar o Ollama localmente está disponível apenas no aplicativo Windows."
    );
  }
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke<string>("start_local_ollama");
}

export async function installLocalOllamaViaShell(): Promise<void> {
  if (!isTauriDesktop()) {
    throw new Error(
      "O instalador 1-clique está disponível apenas no aplicativo Windows."
    );
  }
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("install_local_ollama");
}

export async function syncTrayPreferenceWithShell(
  minimizeToTray: boolean
): Promise<void> {
  if (!isTauriDesktop()) return;
  try {
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("set_minimize_to_tray", { enabled: minimizeToTray });
  } catch {
    // Non-fatal if shell command not yet available
  }
}

export async function saveBackupWithNativeDialog(
  jsonText: string,
  defaultFileName: string
): Promise<string | null> {
  if (isTauriDesktop()) {
    const [{ save }, { invoke }] = await Promise.all([
      import("@tauri-apps/plugin-dialog"),
      import("@tauri-apps/api/core"),
    ]);
    const targetPath = await save({
      title: "Exportar Backup do Backend Cognitive Lab",
      defaultPath: defaultFileName,
      filters: [
        { name: "Backup Backend Cognitive Lab", extensions: ["bclbackup", "json"] },
      ],
    });
    if (!targetPath) return null;
    await invoke("write_text_file", { path: targetPath, contents: jsonText });
    return targetPath;
  }

  if (typeof document === "undefined") return null;
  const blob = new Blob([jsonText], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = defaultFileName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
  return defaultFileName;
}

export async function pickBackupWithNativeDialog(): Promise<string | null> {
  if (isTauriDesktop()) {
    const [{ open }, { invoke }] = await Promise.all([
      import("@tauri-apps/plugin-dialog"),
      import("@tauri-apps/api/core"),
    ]);
    const selected = await open({
      title: "Selecionar Backup (.bclbackup) para Restaurar",
      multiple: false,
      directory: false,
      filters: [
        { name: "Backup Backend Cognitive Lab", extensions: ["bclbackup", "json"] },
      ],
    });
    if (!selected || Array.isArray(selected)) return null;
    return invoke<string>("read_text_file", { path: selected });
  }

  if (typeof document === "undefined") return null;
  return new Promise<string | null>((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".bclbackup,.json,application/json";
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) {
        resolve(null);
        return;
      }
      const reader = new FileReader();
      reader.onload = () =>
        resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsText(file, "utf-8");
    };
    input.click();
  });
}

export async function windowMinimize(): Promise<void> {
  if (!isTauriDesktop()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().minimize();
}

export async function windowToggleMaximize(): Promise<boolean> {
  if (!isTauriDesktop()) return false;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  await win.toggleMaximize();
  return win.isMaximized();
}

export async function windowClose(): Promise<void> {
  if (!isTauriDesktop()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().close();
}

export async function isWindowMaximized(): Promise<boolean> {
  if (!isTauriDesktop()) return false;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  return getCurrentWindow().isMaximized();
}
