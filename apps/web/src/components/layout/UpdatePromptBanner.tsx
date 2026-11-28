"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import {
  checkForAppUpdate,
  downloadAuthorizedAppUpdate,
  installAuthorizedAppUpdate,
  isTauriDesktop,
  type AppUpdateCheckResult,
  type AppUpdateProgress,
} from "@/lib/desktop-bridge";

type BannerStage =
  | "hidden"
  | "awaiting_download_approval"
  | "downloading"
  | "awaiting_install_approval"
  | "installing";

const SESSION_DISMISS_KEY = "bcl_dismissed_update_version_v1";

function formatMegabytes(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function UpdatePromptBanner() {
  const [stage, setStage] = useState<BannerStage>("hidden");
  const [info, setInfo] = useState<AppUpdateCheckResult | null>(null);
  const [progress, setProgress] = useState<AppUpdateProgress>({
    downloadedBytes: 0,
    totalBytes: null,
    percent: 0,
  });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isTauriDesktop()) return;

    const applyUpdateResult = (
      res: AppUpdateCheckResult,
      ignoreSessionDismiss: boolean
    ) => {
      if (!res.available || !res.version) return;
      if (!ignoreSessionDismiss) {
        try {
          const dismissedVer =
            window.sessionStorage.getItem(SESSION_DISMISS_KEY);
          if (dismissedVer === res.version) return;
        } catch {
          // ignore sessionStorage issues
        }
      }
      setInfo(res);
      setError(null);
      setStage(
        res.alreadyDownloaded
          ? "awaiting_install_approval"
          : "awaiting_download_approval"
      );
    };

    // Silent check on boot (does NOT download anything without user approval)
    void checkForAppUpdate(false)
      .then((res) => {
        if (res) applyUpdateResult(res, false);
      })
      .catch(() => {});

    const onManualUpdateFound = (evt: Event) => {
      const custom = evt as CustomEvent<AppUpdateCheckResult>;
      if (custom.detail) {
        applyUpdateResult(custom.detail, true);
      }
    };

    window.addEventListener("bcl:update-available", onManualUpdateFound);
    return () => {
      window.removeEventListener("bcl:update-available", onManualUpdateFound);
    };
  }, []);

  if (stage === "hidden" || !info || !info.version) {
    return null;
  }

  const handleDismiss = () => {
    try {
      if (info.version) {
        window.sessionStorage.setItem(SESSION_DISMISS_KEY, info.version);
      }
    } catch {
      // ignore
    }
    setStage("hidden");
  };

  const handleApproveDownload = async () => {
    setError(null);
    setProgress({ downloadedBytes: 0, totalBytes: null, percent: 0 });
    setStage("downloading");
    try {
      await downloadAuthorizedAppUpdate((p) => setProgress(p));
      setStage("awaiting_install_approval");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível baixar o pacote de atualização."
      );
      setStage("awaiting_download_approval");
    }
  };

  const handleApproveInstall = async () => {
    setError(null);
    setStage("installing");
    try {
      await installAuthorizedAppUpdate();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Falha ao iniciar a instalação da atualização."
      );
      setStage("awaiting_install_approval");
    }
  };

  return (
    <div
      data-testid="app-update-banner"
      role="region"
      aria-label="Atualização disponível do aplicativo"
      className="mx-auto mt-4 w-full max-w-6xl px-4 sm:px-6 lg:px-10"
    >
      <div className="rounded-2xl border border-accent/35 bg-surface p-4 shadow-lg shadow-black/30">
        {stage === "awaiting_download_approval" && (
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-accent/15 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-200">
                  <Sparkles className="h-3 w-3 text-accent" />
                  Nova versão v{info.version}
                </span>
                <span className="text-xs text-slate-400">
                  Versão instalada: v{info.currentVersion}
                </span>
              </div>
              <p className="text-xs text-slate-200">
                Uma nova atualização da branch{" "}
                <code className="rounded bg-canvas px-1 py-0.5 font-mono text-indigo-200">
                  main
                </code>{" "}
                está disponível. Autoriza o download do pacote assinado?
              </p>
              {info.notes && (
                <p className="line-clamp-2 text-[11px] text-slate-400">
                  {info.notes}
                </p>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                data-testid="approve-update-download-btn"
                onClick={() => void handleApproveDownload()}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-accent-strong px-3.5 text-xs font-semibold text-white transition-colors hover:bg-indigo-500"
              >
                <Download className="h-3.5 w-3.5" />
                Autorizar e Baixar
              </button>
              <button
                type="button"
                onClick={handleDismiss}
                className="inline-flex h-9 items-center gap-1 rounded-xl border border-line px-3 text-xs font-medium text-slate-400 transition-colors hover:border-line-strong hover:text-slate-200"
              >
                Agora não
              </button>
            </div>
          </div>
        )}

        {stage === "downloading" && (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-2 font-medium text-slate-200">
                <RefreshCw className="h-3.5 w-3.5 animate-spin text-accent" />
                Baixando e verificando assinatura Ed25519 (v{info.version})...
              </span>
              <span className="num text-slate-400">
                {progress.percent !== null
                  ? `${progress.percent}%`
                  : formatMegabytes(progress.downloadedBytes)}
                {progress.totalBytes
                  ? ` (${formatMegabytes(progress.downloadedBytes)} / ${formatMegabytes(progress.totalBytes)})`
                  : ""}
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-canvas">
              <div
                className="h-full rounded-full bg-accent-strong transition-all duration-150"
                style={{ width: `${progress.percent ?? 35}%` }}
              />
            </div>
          </div>
        )}

        {(stage === "awaiting_install_approval" || stage === "installing") && (
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                <span className="text-xs font-semibold text-emerald-200">
                  Download concluído e assinatura criptográfica validada (v
                  {info.version})
                </span>
              </div>
              <p className="text-xs text-slate-300">
                Autoriza fechar o aplicativo agora, aplicar a atualização e
                reiniciar automaticamente? (Seus estudos e cards FSRS locais são
                preservados).
              </p>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                disabled={stage === "installing"}
                data-testid="approve-update-install-btn"
                onClick={() => void handleApproveInstall()}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                {stage === "installing"
                  ? "Aplicando e reiniciando..."
                  : "Autorizar Instalação e Reiniciar"}
              </button>
              {stage !== "installing" && (
                <button
                  type="button"
                  onClick={handleDismiss}
                  aria-label="Aplicar atualização depois"
                  className="inline-flex h-9 items-center gap-1 rounded-xl border border-line px-3 text-xs font-medium text-slate-400 transition-colors hover:border-line-strong hover:text-slate-200"
                >
                  <X className="h-3.5 w-3.5" />
                  Aplicar depois
                </button>
              )}
            </div>
          </div>
        )}

        {error && (
          <p className="mt-2.5 rounded-xl border border-rose-500/35 bg-rose-950/35 px-3 py-2 text-xs text-rose-200">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
