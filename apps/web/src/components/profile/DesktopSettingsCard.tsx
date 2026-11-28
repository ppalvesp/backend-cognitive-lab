"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  FolderOpen,
  HardDrive,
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

export function DesktopSettingsCard() {
  const { token, logout } = useAuth();
  const [isDesktop, setIsDesktop] = useState(false);
  const [config, setConfig] = useState<RuntimeConfigRead | null>(null);
  const [tutorStatus, setTutorStatus] =
    useState<TutorRuntimeStatusResponse | null>(null);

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
        prefer_local_ollama: preferLocalOllama,
        minimize_to_tray: minimizeToTray,
      });
      setConfig(updated);
      void syncTrayPreferenceWithShell(updated.minimize_to_tray);
      setFeedback("Preferências salvas e aplicadas imediatamente.");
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
    setFeedback(null);
    try {
      const status = await fetchTutorStatus();
      setTutorStatus(status);
      setFeedback(
        status.ollama_reachable
          ? `Ollama local conectado com sucesso (${status.installed_ollama_models.length} modelo(s) disponível(is)).`
          : "Ollama local não está respondendo no momento. Verifique se o serviço do Ollama está aberto no seu computador."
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
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <HardDrive className="h-4 w-4 text-accent" />
          <h2 className="text-base font-semibold text-slate-50">
            Aplicativo Windows & Backup Local
          </h2>
        </div>
        <p className="text-xs text-slate-400">
          Ajuste o comportamento da janela, verifique atualizações e faça backup
          portável do seu progresso de estudos e revisões FSRS.
        </p>
      </div>

      {loading ? (
        <div className="h-28 animate-pulse rounded-xl border border-line bg-canvas/50" />
      ) : (
        <>
          <form onSubmit={handleSaveSettings} className="space-y-4">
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
