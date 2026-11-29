"use client";

import { useEffect, useState } from "react";
import {
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  Database,
  KeyRound,
  Play,
  Power,
  RefreshCw,
  Save,
  Terminal,
} from "lucide-react";
import {
  fetchRuntimeConfig,
  fetchTutorStatus,
  updateRuntimeConfig,
} from "@/lib/api";
import {
  installLocalOllamaViaShell,
  isTauriDesktop,
  startLocalOllamaViaShell,
} from "@/lib/desktop-bridge";
import type {
  RuntimeConfigRead,
  TutorRuntimeStatusResponse,
} from "@/lib/types";

const OLLAMA_SETUP_SCRIPT = `# Instala o Ollama (via winget) e baixa os modelos locais do Backend Cognitive Lab
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
  $env:Path = "$env:LOCALAPPDATA\\Programs\\Ollama;$env:Path"
}
Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
ollama pull bge-m3
ollama pull qwen3:8b`;

function formatBytes(bytes: number): string {
  if (bytes <= 0) return "0 KB";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DeveloperToolsView() {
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

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testingOllama, setTestingOllama] = useState(false);
  const [startingOllama, setStartingOllama] = useState(false);
  const [installingOllama, setInstallingOllama] = useState(false);
  const [copiedScript, setCopiedScript] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setIsDesktop(isTauriDesktop());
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
        if (tutor) setTutorStatus(tutor);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Erro ao carregar configurações de desenvolvedor."
        );
      })
      .finally(() => setLoading(false));

    return () => controller.abort();
  }, []);

  const handleSaveAdvanced = async (e: React.FormEvent) => {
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
      });
      setConfig(updated);
      setOpenrouterKeyInput("");
      setClearKey(false);
      setFeedback(
        "Configurações avançadas gravadas em config.json e aplicadas em tempo real."
      );
      const refreshedTutor = await fetchTutorStatus().catch(() => null);
      if (refreshedTutor) setTutorStatus(refreshedTutor);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Erro ao salvar configurações avançadas."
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
          ? `Ollama online em ${status.ollama_base_url}. Modelos: ${status.installed_ollama_models.join(", ") || "nenhum modelo baixado ainda"}.`
          : `Ollama não respondeu em ${status.ollama_base_url}. Use o instalador abaixo para instalar e baixar qwen3:8b + bge-m3.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao testar Ollama.");
    } finally {
      setTestingOllama(false);
    }
  };

  const handleStartOllama = async () => {
    setStartingOllama(true);
    setError(null);
    setFeedback(null);
    try {
      const launchMsg = await startLocalOllamaViaShell();
      setFeedback(`${launchMsg} Verificando conexão...`);

      // Poll up to 4 times (~6s total) until Ollama responds on 127.0.0.1:11434
      let latestStatus: TutorRuntimeStatusResponse | null = null;
      for (let attempt = 0; attempt < 4; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        latestStatus = await fetchTutorStatus().catch(() => null);
        if (latestStatus?.ollama_reachable) {
          break;
        }
      }

      if (latestStatus) {
        setTutorStatus(latestStatus);
        if (latestStatus.ollama_reachable) {
          setFeedback(
            `Ollama aberto e online em ${latestStatus.ollama_base_url}! Modelos: ${latestStatus.installed_ollama_models.join(", ") || "nenhum modelo baixado ainda"}.`
          );
        } else {
          setFeedback(
            `${launchMsg} Ele ainda está inicializando — clique em 'Testar Conexão Ollama' em alguns segundos.`
          );
        }
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível abrir o Ollama localmente."
      );
    } finally {
      setStartingOllama(false);
    }
  };

  const handleRunOllamaInstaller = async () => {
    setInstallingOllama(true);
    setError(null);
    setFeedback(null);
    try {
      await installLocalOllamaViaShell();
      setFeedback(
        "Terminal de instalação do Ollama aberto! Aguarde concluir o download de bge-m3 e qwen3:8b e depois clique em 'Testar Conexão Ollama'."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível abrir o instalador automático do Ollama."
      );
    } finally {
      setInstallingOllama(false);
    }
  };

  const handleCopyScript = async () => {
    try {
      await navigator.clipboard.writeText(OLLAMA_SETUP_SCRIPT);
      setCopiedScript(true);
      setTimeout(() => setCopiedScript(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/25 bg-accent/10 px-2.5 py-0.5 font-mono text-[11px] font-medium text-indigo-200">
            <Terminal className="h-3 w-3" />
            Área Técnica · Desenvolvedor & Testadores
          </span>
          <h1 className="mt-2 text-2xl font-bold text-white">
            Provedores de IA, Banco Local & Script Ollama
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Configure chaves OpenRouter, URL/modelo do Ollama ou instale o motor
            de IA local neste computador com um clique.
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

      {/* 1. Local Ollama 1-Click Installer for Friends/Testers */}
      <section className="space-y-4 rounded-2xl border border-emerald-500/25 bg-surface p-5 sm:p-6">
        <div className="space-y-1">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-50">
            <Cpu className="h-4 w-4 text-emerald-400" />
            Instalar Ollama Local neste PC (qwen3:8b + bge-m3)
          </h2>
          <p className="text-xs leading-relaxed text-slate-400">
            Para rodar a correção discursiva e o Tutor RAG 100% localmente sem
            pagar API, instale o Ollama e baixe os modelos oficiais do projeto
            (~5,8 GB no total).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {isDesktop && (
            <>
              <button
                type="button"
                disabled={startingOllama || installingOllama}
                data-testid="start-local-ollama-btn"
                onClick={() => void handleStartOllama()}
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
              >
                <Power className="h-3.5 w-3.5" />
                {startingOllama ? "Abrindo Ollama..." : "Abrir Ollama"}
              </button>

              <button
                type="button"
                disabled={installingOllama || startingOllama}
                data-testid="install-local-ollama-btn"
                onClick={() => void handleRunOllamaInstaller()}
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-emerald-600 px-4 text-xs font-semibold text-white transition-colors hover:bg-emerald-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {installingOllama
                  ? "Abrindo instalador..."
                  : "Instalar Ollama e Baixar Modelos Agora"}
              </button>
            </>
          )}

          <button
            type="button"
            onClick={() => void handleCopyScript()}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-canvas px-3.5 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong hover:text-white"
          >
            {copiedScript ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-400" />
                Script copiado!
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5 text-accent" />
                Copiar Script PowerShell
              </>
            )}
          </button>
        </div>

        <pre className="overflow-x-auto rounded-xl border border-line-strong bg-canvas p-3.5 font-mono text-[11px] leading-relaxed text-slate-300">
          <code>{OLLAMA_SETUP_SCRIPT}</code>
        </pre>
      </section>

      {/* 2. OpenRouter & Ollama Endpoint Settings */}
      <section className="space-y-4 rounded-2xl border border-line bg-surface p-5 sm:p-6">
        <div className="space-y-1">
          <h2 className="flex items-center gap-2 text-base font-semibold text-slate-50">
            <KeyRound className="h-4 w-4 text-accent" />
            OpenRouter API & Endpoint Ollama
          </h2>
          <p className="text-xs text-slate-400">
            Se preferir usar modelos na nuvem (ou apontar o Ollama para outro
            servidor), salve as credenciais abaixo — elas ficam gravadas em{" "}
            <code className="rounded bg-canvas px-1 py-0.5 font-mono text-slate-300">
              config.json
            </code>
            .
          </p>
        </div>

        {loading ? (
          <div className="h-32 animate-pulse rounded-xl border border-line bg-canvas/50" />
        ) : (
          <form onSubmit={handleSaveAdvanced} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">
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
                <label className="text-xs font-medium text-slate-300">
                  URL do Ollama Local / Remoto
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

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? "Salvando..." : "Salvar Configurações Avançadas"}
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
                Testar Conexão Ollama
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
            </div>
          </form>
        )}

        {config?.database_path && (
          <div className="border-t border-line pt-3 text-[11px] text-slate-500">
            <p className="font-semibold text-slate-400">Banco SQLite Local:</p>
            <p className="mt-0.5 break-all font-mono">{config.database_path}</p>
          </div>
        )}
      </section>

      {feedback && (
        <div className="flex items-start gap-2 rounded-xl border border-emerald-500/35 bg-emerald-950/30 p-3.5 text-xs text-emerald-100">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <span>{feedback}</span>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-3.5 text-xs text-rose-200">
          {error}
        </div>
      )}
    </div>
  );
}
