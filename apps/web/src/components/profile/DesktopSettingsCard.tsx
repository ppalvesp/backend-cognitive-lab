"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  Database,
  Download,
  FolderOpen,
  HardDrive,
  KeyRound,
  RefreshCw,
  Save,
  Upload,
} from "lucide-react";
import {
  exportPortableBackup,
  fetchRuntimeConfig,
  fetchTutorStatus,
  importPortableBackup,
  updateRuntimeConfig,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  checkForAppUpdate,
  getDesktopAppVersion,
  isTauriDesktop,
  openLocalDataFolder,
  pickBackupWithNativeDialog,
  saveBackupWithNativeDialog,
  syncTrayPreferenceWithShell,
} from "@/lib/desktop-bridge";
import type {
  PortableBackupPayload,
  RuntimeConfigRead,
  TutorRuntimeStatusResponse,
} from "@/lib/types";

function formatBytes(bytes: number): string {
  if (bytes <= 0) return "0 KB";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DesktopSettingsCard() {
  const { token, logout } = useAuth();
  const [isDesktop, setIsDesktop] = useState(false);
  const [config, setConfig] = useState<RuntimeConfigRead | null>(null);
  const [tutorStatus, setTutorStatus] =
    useState<TutorRuntimeStatusResponse | null>(null);

  const [openrouterKeyInput, setOpenrouterKeyInput] = useState("");
  const [clearKey, setClearKey] = useState(false);
  const [openrouterModel, setOpenrouterModel] = useState(
    "google/gemini-2.5-flash"
  );
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState("http://127.0.0.1:11434");
  const [ollamaChatModel, setOllamaChatModel] = useState("qwen3:8b");
  const [preferLocalOllama, setPreferLocalOllama] = useState(true);
  const [minimizeToTray, setMinimizeToTray] = useState(false);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [backupBusy, setBackupBusy] = useState(false);
  const [testingOllama, setTestingOllama] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [appVersion, setAppVersion] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const desktopActive = isTauriDesktop();
    setIsDesktop(desktopActive);
    if (desktopActive) {
      void getDesktopAppVersion().then(setAppVersion);
    }
    const controller = new AbortController();
    Promise.all([
      fetchRuntimeConfig(controller.signal),
      fetchTutorStatus(controller.signal).catch(() => null),
    ])
      .then(([cfg, tutor]) => {
        setConfig(cfg);
        setOpenrouterModel(cfg.openrouter_model);
        setOllamaBaseUrl(cfg.ollama_base_url);
        setOllamaChatModel(cfg.ollama_chat_model);
        setPreferLocalOllama(cfg.prefer_local_ollama);
        setMinimizeToTray(cfg.minimize_to_tray);
        void syncTrayPreferenceWithShell(cfg.minimize_to_tray);
        if (tutor) setTutorStatus(tutor);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Não foi possível ler as configurações locais."
        );
      })
      .finally(() => setLoading(false));

    return () => controller.abort();
  }, []);

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await updateRuntimeConfig({
        ...(clearKey
          ? { openrouter_api_key: "" }
          : openrouterKeyInput.trim()
            ? { openrouter_api_key: openrouterKeyInput.trim() }
            : {}),
        openrouter_model: openrouterModel.trim(),
        ollama_base_url: ollamaBaseUrl.trim(),
        ollama_chat_model: ollamaChatModel.trim(),
        prefer_local_ollama: preferLocalOllama,
        minimize_to_tray: minimizeToTray,
      });
      setConfig(updated);
      setOpenrouterKeyInput("");
      setClearKey(false);
      void syncTrayPreferenceWithShell(updated.minimize_to_tray);
      setFeedback(
        "Configurações salvas em config.json e aplicadas imediatamente (sem reiniciar)."
      );
      const refreshedTutor = await fetchTutorStatus().catch(() => null);
      if (refreshedTutor) setTutorStatus(refreshedTutor);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao salvar configurações."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleTestOllama = async () => {
    setTestingOllama(true);
    setError(null);
    try {
      const status = await fetchTutorStatus();
      setTutorStatus(status);
      setFeedback(
        status.ollama_reachable
          ? `Ollama conectado em ${status.ollama_base_url} (${status.installed_ollama_models.length} modelo(s) instalado(s)).`
          : `Ollama não respondeu em ${status.ollama_base_url}. O Tutor continuará operando via OpenRouter ou RAG determinístico offline.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao testar Ollama.");
    } finally {
      setTestingOllama(false);
    }
  };

  const handleManualUpdateCheck = async () => {
    setCheckingUpdate(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await checkForAppUpdate(true);
      if (!res) {
        setFeedback(
          "Verificação nativa disponível apenas dentro do aplicativo Windows instalado."
        );
      } else if (res.available && res.version) {
        setFeedback(
          `Nova versão v${res.version} encontrada! Autorize o download no aviso exibido no topo da janela.`
        );
      } else {
        setFeedback(
          `Você já está usando a versão mais recente publicada (v${res.currentVersion}).`
        );
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Erro ao verificar atualizações no GitHub."
      );
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleExportBackup = async () => {
    setBackupBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const payload = await exportPortableBackup(token);
      const todayStamp = new Date().toISOString().slice(0, 10);
      const savedPath = await saveBackupWithNativeDialog(
        JSON.stringify(payload, null, 2),
        `backend-cognitive-lab-${todayStamp}.bclbackup`
      );
      if (savedPath) {
        setFeedback(`Backup exportado com sucesso em: ${savedPath}`);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Falha ao exportar backup."
      );
    } finally {
      setBackupBusy(false);
    }
  };

  const handleImportBackup = async () => {
    setBackupBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const rawText = await pickBackupWithNativeDialog();
      if (!rawText) {
        setBackupBusy(false);
        return;
      }
      const parsed = JSON.parse(rawText) as PortableBackupPayload;
      const summary = await importPortableBackup(parsed, token);
      logout();
      setFeedback(summary.message);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Arquivo de backup inválido ou corrompido."
      );
    } finally {
      setBackupBusy(false);
    }
  };

  return (
    <section
      data-testid="desktop-settings-card"
      className="space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <HardDrive className="h-4 w-4 text-accent" />
            <h2 className="text-base font-semibold text-slate-50">
              Aplicativo Windows, IA & Dados Locais
            </h2>
          </div>
          <p className="text-xs text-slate-400">
            Configure provedores de IA (sem editar arquivos{" "}
            <code className="rounded bg-canvas px-1 py-0.5 font-mono text-slate-300">
              .env
            </code>
            ), comportamento da janela e faça backup portável do seu progresso
            FSRS.
          </p>
        </div>

        {config && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-1 font-mono text-[11px] font-medium text-emerald-300">
            <Database className="h-3 w-3" />
            {config.database_dialect.toUpperCase()} ·{" "}
            {formatBytes(config.database_size_bytes)}
          </span>
        )}
      </div>

      {loading ? (
        <div className="h-32 animate-pulse rounded-xl border border-line bg-canvas/50" />
      ) : (
        <>
          <form onSubmit={handleSaveSettings} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <KeyRound className="h-3.5 w-3.5 text-accent" />
                  Chave OpenRouter API
                </label>
                <input
                  type="password"
                  value={openrouterKeyInput}
                  onChange={(e) => {
                    setOpenrouterKeyInput(e.target.value);
                    if (clearKey) setClearKey(false);
                  }}
                  placeholder={
                    config?.has_openrouter_api_key
                      ? `Configurada (${config.openrouter_api_key_masked})`
                      : "sk-or-v1-... (opcional)"
                  }
                  className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 font-mono text-xs text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
                />
                {config?.has_openrouter_api_key && (
                  <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-400">
                    <input
                      type="checkbox"
                      checked={clearKey}
                      onChange={(e) => setClearKey(e.target.checked)}
                      className="rounded border-line-strong bg-canvas accent-accent-strong"
                    />
                    Remover chave salva ao salvar
                  </label>
                )}
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Modelo OpenRouter
                </label>
                <input
                  type="text"
                  value={openrouterModel}
                  onChange={(e) => setOpenrouterModel(e.target.value)}
                  className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 font-mono text-xs text-slate-100 focus:border-accent focus:outline-none"
                />
              </div>

              <div className="space-y-1.5">
                <label className="flex items-center gap-1.5 text-xs font-medium text-slate-300">
                  <Cpu className="h-3.5 w-3.5 text-emerald-400" />
                  URL do Ollama Local
                </label>
                <input
                  type="text"
                  value={ollamaBaseUrl}
                  onChange={(e) => setOllamaBaseUrl(e.target.value)}
                  className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 font-mono text-xs text-slate-100 focus:border-accent focus:outline-none"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
                  Modelo Chat Ollama
                </label>
                <input
                  type="text"
                  value={ollamaChatModel}
                  onChange={(e) => setOllamaChatModel(e.target.value)}
                  className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 font-mono text-xs text-slate-100 focus:border-accent focus:outline-none"
                />
              </div>
            </div>

            <div className="flex flex-col gap-2.5 rounded-xl border border-line bg-canvas/60 p-3.5 text-xs text-slate-300">
              <label className="flex items-center justify-between gap-3">
                <span>
                  Priorizar <strong>Ollama Local</strong> antes do OpenRouter
                </span>
                <input
                  type="checkbox"
                  checked={preferLocalOllama}
                  onChange={(e) => setPreferLocalOllama(e.target.checked)}
                  className="h-4 w-4 rounded accent-accent-strong"
                />
              </label>

              <label className="flex items-center justify-between gap-3 border-t border-line pt-2.5">
                <span>
                  Minimizar para a <strong>Bandeja do Sistema (Tray)</strong> ao
                  fechar a janela
                </span>
                <input
                  type="checkbox"
                  checked={minimizeToTray}
                  onChange={(e) => setMinimizeToTray(e.target.checked)}
                  className="h-4 w-4 rounded accent-accent-strong"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="submit"
                disabled={saving}
                data-testid="save-runtime-config-btn"
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? "Salvando..." : "Salvar Configurações"}
              </button>

              <button
                type="button"
                onClick={() => void handleTestOllama()}
                disabled={testingOllama}
                className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${testingOllama ? "animate-spin" : ""}`}
                />
                Testar Ollama
                {tutorStatus && (
                  <span
                    className={`h-2 w-2 rounded-full ${
                      tutorStatus.ollama_reachable
                        ? "bg-emerald-400"
                        : "bg-slate-600"
                    }`}
                  />
                )}
              </button>

              {isDesktop && (
                <button
                  type="button"
                  data-testid="check-updates-btn"
                  disabled={checkingUpdate}
                  onClick={() => void handleManualUpdateCheck()}
                  className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 text-accent ${checkingUpdate ? "animate-spin" : ""}`}
                  />
                  {checkingUpdate
                    ? "Consultando GitHub..."
                    : `Verificar Atualizações${appVersion ? ` (v${appVersion})` : ""}`}
                </button>
              )}
            </div>
          </form>

          {/* Local Backup & AppData Section */}
          <div className="space-y-3 border-t border-line pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-slate-200">
                  Backup Portável & Pasta de Dados
                </p>
                {config?.data_dir && (
                  <p className="mt-0.5 break-all font-mono text-[11px] text-slate-500">
                    {config.data_dir}
                  </p>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={backupBusy}
                data-testid="export-backup-btn"
                onClick={() => void handleExportBackup()}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5 text-accent" />
                Exportar Backup (.bclbackup)
              </button>

              <button
                type="button"
                disabled={backupBusy}
                data-testid="import-backup-btn"
                onClick={() => void handleImportBackup()}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5 text-emerald-400" />
                Restaurar Backup
              </button>

              {isDesktop && config?.data_dir && (
                <button
                  type="button"
                  onClick={() => void openLocalDataFolder(config.data_dir)}
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                >
                  <FolderOpen className="h-3.5 w-3.5 text-amber-300" />
                  Abrir Pasta de Dados
                </button>
              )}
            </div>
          </div>

          {feedback && (
            <div className="flex items-start gap-2 rounded-xl border border-emerald-500/35 bg-emerald-950/30 p-3 text-xs text-emerald-100">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <span>{feedback}</span>
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}
        </>
      )}
    </section>
  );
}
