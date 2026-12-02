"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  fetchSummaryArtifactBlob,
  fetchSummaryJobStatus,
  saveSummaryArtifactToPath,
  startSummaryGeneration,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { isTauriDesktop } from "@/lib/desktop-bridge";
import type { SummaryJobStatusResponse } from "@/lib/types";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function SummariesGeneratorView() {
  const { token } = useAuth();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [files, setFiles] = useState<File[]>([]);
  const [discipline, setDiscipline] = useState("");
  const [examName, setExamName] = useState("N2");
  const [themesHint, setThemesHint] = useState("");
  const [institution, setInstitution] = useState("NECA");
  const [authorName, setAuthorName] = useState("Pedro Paulo");
  const [authorGroup, setAuthorGroup] = useState("Turma 34");
  const [orderedBy, setOrderedBy] = useState("");
  const [questionsPerSection, setQuestionsPerSection] = useState(3);
  const [provider, setProvider] = useState<"ollama" | "openrouter">("openrouter");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<SummaryJobStatusResponse | null>(null);
  const [downloadingKind, setDownloadingKind] = useState<"pdf" | "html" | null>(
    null
  );
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [htmlPreviewUrl, setHtmlPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (htmlPreviewUrl) {
        URL.revokeObjectURL(htmlPreviewUrl);
      }
    };
  }, [htmlPreviewUrl]);

  useEffect(() => {
    if (!job || (job.status !== "queued" && job.status !== "running")) {
      return;
    }

    const controller = new AbortController();
    const timer = window.setInterval(async () => {
      try {
        const updated = await fetchSummaryJobStatus(
          job.job_id,
          token,
          controller.signal
        );
        setJob(updated);
        if (updated.status === "completed" || updated.status === "failed") {
          window.clearInterval(timer);
        }
      } catch {
        // Ignore transient poll errors while backend is busy
      }
    }, 2000);

    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [job, token]);

  const handleAddFiles = (incoming: FileList | null) => {
    if (!incoming) return;
    const allowedExts = [".pdf", ".pptx", ".docx", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".md"];
    const valid = Array.from(incoming).filter((f) => {
      const lower = f.name.toLowerCase();
      return allowedExts.some((ext) => lower.endsWith(ext));
    });
    if (valid.length === 0) {
      setError("Selecione arquivos nos formatos PDF, PPTX, DOCX, PNG/JPG ou TXT.");
      return;
    }
    setError(null);
    setFiles((prev) => {
      const existingNames = new Set(prev.map((f) => `${f.name}:${f.size}`));
      const unique = valid.filter(
        (f) => !existingNames.has(`${f.name}:${f.size}`)
      );
      return [...prev, ...unique];
    });
  };

  const handleRemoveFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (files.length === 0) {
      setError("Adicione pelo menos um PDF (slides ou prova antiga).");
      return;
    }
    if (!discipline.trim()) {
      setError("Informe o nome da disciplina.");
      return;
    }

    setError(null);
    setSubmitting(true);
    if (htmlPreviewUrl) {
      URL.revokeObjectURL(htmlPreviewUrl);
      setHtmlPreviewUrl(null);
    }

    try {
      const created = await startSummaryGeneration({
        token,
        files,
        discipline: discipline.trim(),
        examName: examName.trim() || "N1",
        themesHint: themesHint.trim(),
        institution: institution.trim() || "NECA",
        authorName: authorName.trim() || "Pedro Paulo",
        authorGroup: authorGroup.trim() || "Turma 34",
        orderedBy: orderedBy.trim(),
        questionsPerSection,
        provider,
      });
      setJob(created);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível iniciar a geração do resumo."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownload = async (kind: "pdf" | "html") => {
    if (!job) return;
    setDownloadingKind(kind);
    setError(null);
    setSavedNotice(null);
    const slug = `${discipline || "resumo"}-${examName || "prova"}`
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "resumo-prova";
    const defaultName = `${slug}.${kind}`;

    try {
      if (isTauriDesktop()) {
        const { save } = await import("@tauri-apps/plugin-dialog");
        const targetPath = await save({
          title: `Salvar ${kind.toUpperCase()} gerado`,
          defaultPath: defaultName,
          filters: [
            {
              name: kind === "pdf" ? "Documento PDF" : "Documento HTML",
              extensions: [kind],
            },
          ],
        });
        if (!targetPath) return;
        const savedPath = await saveSummaryArtifactToPath(
          job.job_id,
          kind,
          targetPath,
          token
        );
        setSavedNotice(`Arquivo salvo em: ${savedPath}`);
        return;
      }

      const blob = await fetchSummaryArtifactBlob(job.job_id, kind, token);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = defaultName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setSavedNotice(`Download iniciado: ${defaultName}`);
      window.setTimeout(() => URL.revokeObjectURL(url), 15000);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Erro ao baixar ${kind.toUpperCase()}.`
      );
    } finally {
      setDownloadingKind(null);
    }
  };

  const handlePreviewHtml = async () => {
    if (!job) return;
    setDownloadingKind("html");
    try {
      const blob = await fetchSummaryArtifactBlob(job.job_id, "html", token);
      const url = URL.createObjectURL(blob);
      if (htmlPreviewUrl) URL.revokeObjectURL(htmlPreviewUrl);
      setHtmlPreviewUrl(url);
      window.open(url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao abrir pré-visualização HTML."
      );
    } finally {
      setDownloadingKind(null);
    }
  };

  const isRunning = job?.status === "queued" || job?.status === "running";

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      {/* Formulário + Upload */}
      <form
        onSubmit={handleSubmit}
        className="space-y-5 rounded-2xl border border-line bg-surface p-5 lg:col-span-7"
      >
        <div>
          <label className="mb-2 block text-xs font-medium uppercase tracking-wider text-slate-400">
            1. Slides, capítulos, imagens e provas antigas (PDF, PPTX, DOCX, PNG/JPG)
          </label>
          <div
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              handleAddFiles(e.dataTransfer.files);
            }}
            onClick={() => fileInputRef.current?.click()}
            className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-line bg-canvas/50 px-4 py-7 text-center transition hover:border-accent/60 hover:bg-canvas"
          >
            <UploadCloud className="mb-2 h-7 w-7 text-accent" />
            <p className="text-sm font-medium text-slate-200">
              Arraste os arquivos aqui ou clique para selecionar
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Suporta múltiplos arquivos: PDF, PPTX, DOCX, PNG, JPG, WEBP e TXT
            </p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.pptx,.docx,.png,.jpg,.jpeg,.webp,.txt,.md,application/pdf"
              multiple
              className="hidden"
              onChange={(e) => handleAddFiles(e.target.files)}
            />
          </div>

          {files.length > 0 && (
            <ul className="mt-3 space-y-1.5">
              {files.map((file, idx) => (
                <li
                  key={`${file.name}-${idx}`}
                  className="flex items-center justify-between rounded-lg border border-line bg-canvas/40 px-3 py-2 text-xs"
                >
                  <span className="flex min-w-0 items-center gap-2 text-slate-200">
                    <FileText className="h-4 w-4 shrink-0 text-accent" />
                    <span className="truncate">{file.name}</span>
                    <span className="shrink-0 text-slate-500">
                      ({formatBytes(file.size)})
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => handleRemoveFile(idx)}
                    className="ml-2 rounded p-1 text-slate-400 hover:bg-rose-500/10 hover:text-rose-400"
                    title="Remover arquivo"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Disciplina *
            </label>
            <input
              type="text"
              value={discipline}
              onChange={(e) => setDiscipline(e.target.value)}
              placeholder="Ex.: Fisiologia, Genética"
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
              required
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Prova
            </label>
            <input
              type="text"
              value={examName}
              onChange={(e) => setExamName(e.target.value)}
              placeholder="Ex.: N1, N2"
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-medium text-slate-300">
            Temas que entram (opcional)
          </label>
          <textarea
            rows={2}
            value={themesHint}
            onChange={(e) => setThemesHint(e.target.value)}
            placeholder="Ex.: Fisiologia Respiratória (Caps 38-43) e Digestória (Caps 63-67)"
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Instituição
            </label>
            <input
              type="text"
              value={institution}
              onChange={(e) => setInstitution(e.target.value)}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 focus:border-accent focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Autor
            </label>
            <input
              type="text"
              value={authorName}
              onChange={(e) => setAuthorName(e.target.value)}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 focus:border-accent focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Turma
            </label>
            <input
              type="text"
              value={authorGroup}
              onChange={(e) => setAuthorGroup(e.target.value)}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Encomendado por (opcional)
            </label>
            <input
              type="text"
              value={orderedBy}
              onChange={(e) => setOrderedBy(e.target.value)}
              placeholder="Nome / Turma"
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Questões por bloco
            </label>
            <select
              value={questionsPerSection}
              onChange={(e) => setQuestionsPerSection(Number(e.target.value))}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 focus:border-accent focus:outline-none"
            >
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <option key={n} value={n}>
                  {n} questões
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Motor de IA
            </label>
            <select
              value={provider}
              onChange={(e) =>
                setProvider(e.target.value as "ollama" | "openrouter")
              }
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-slate-100 focus:border-accent focus:outline-none"
            >
              <option value="openrouter">OpenRouter API (Padrão Carbon · Completo)</option>
              <option value="ollama">Ollama Local (Compacto · Offline)</option>
            </select>
          </div>
        </div>

        {error && (
          <div className="flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
        )}

        <button
          type="submit"
          disabled={submitting || isRunning}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-accent-strong px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-accent-strong/20 transition hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting || isRunning ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              Gerando resumo e PDF...
            </>
          ) : (
            <>
              <Sparkles className="h-4 w-4" />
              Gerar Resumo + Banco de Questões (PDF)
            </>
          )}
        </button>
      </form>

      {/* Painel de Status & Entrega */}
      <div className="space-y-4 rounded-2xl border border-line bg-surface p-5 lg:col-span-5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-100">
            Pipeline RAG + Formatação 2 Passadas
          </h2>
          <span className="inline-flex items-center gap-1 rounded-full border border-line bg-canvas px-2.5 py-0.5 text-[11px] text-slate-400">
            <Cpu className="h-3 w-3 text-accent" />
            {job?.model_used ?? (provider === "ollama" ? "qwen3:14b" : "OpenRouter")}
          </span>
        </div>

        {!job ? (
          <div className="rounded-xl border border-dashed border-line bg-canvas/40 p-6 text-center text-xs leading-relaxed text-slate-400">
            Envie seus slides, apostilas e provas antigas ao lado e clique em{" "}
            <strong className="text-slate-200">Gerar Resumo</strong>.
            <br />No modo <code className="text-accent">OpenRouter (Padrão Carbon)</code>, o sistema aplica OCR multimodal em pranchas 2×2 nos slides em imagem, busca exemplos-ouro via <code className="text-accent">RAG + MCP</code>, extrai e audita 100% das questões das provas (com figuras), fecha lacunas de cobertura e diagrama o PDF A4 em 2 passadas.
          </div>
        ) : (
          <div className="space-y-4">
            <div className="rounded-xl border border-line bg-canvas/60 p-4">
              <div className="mb-2 flex items-center justify-between text-xs">
                <span className="font-medium text-slate-200">{job.step}</span>
                <span className="font-mono text-accent">
                  {job.progress_pct}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full transition-all duration-500 ${
                    job.status === "failed"
                      ? "bg-rose-500"
                      : job.status === "completed"
                        ? "bg-emerald-500"
                        : "bg-accent"
                  }`}
                  style={{ width: `${job.progress_pct}%` }}
                />
              </div>
            </div>

            {job.status === "failed" && job.error && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
                {job.error}
              </div>
            )}

            {job.status === "completed" && (
              <div className="space-y-4">
                <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                  <span>
                    Concluído! <strong>{job.sections_count}</strong> seções e{" "}
                    <strong>{job.questions_count}</strong> questões comentadas.
                  </span>
                </div>

                {job.coverage_report && (
                  <div className="rounded-xl border border-line bg-canvas/40 p-3.5 text-xs">
                    <div className="flex items-center justify-between text-slate-300">
                      <span>Cobertura automática de termos-chave</span>
                      <span className="font-semibold text-emerald-400">
                        {job.coverage_report.covered_terms}/
                        {job.coverage_report.total_terms_checked} (
                        {Math.round(job.coverage_report.coverage_ratio * 100)}%)
                      </span>
                    </div>
                    {job.coverage_report.missing_terms.length > 0 && (
                      <p className="mt-2 text-[11px] text-slate-400">
                        Termos ausentes no texto:{" "}
                        {job.coverage_report.missing_terms.join(", ")}
                      </p>
                    )}
                  </div>
                )}

                <div className="flex flex-col gap-2.5">
                  <button
                    type="button"
                    disabled={!job.pdf_ready || downloadingKind !== null}
                    onClick={() => handleDownload("pdf")}
                    className="flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
                  >
                    {downloadingKind === "pdf" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Download className="h-4 w-4" />
                    )}
                    Baixar PDF Final (A4 · 2 passadas)
                  </button>

                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      disabled={!job.html_ready || downloadingKind !== null}
                      onClick={handlePreviewHtml}
                      className="flex items-center justify-center gap-1.5 rounded-xl border border-line bg-canvas px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-accent/50 hover:text-white disabled:opacity-50"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      Abrir HTML
                    </button>
                    <button
                      type="button"
                      disabled={!job.html_ready || downloadingKind !== null}
                      onClick={() => handleDownload("html")}
                      className="flex items-center justify-center gap-1.5 rounded-xl border border-line bg-canvas px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-accent/50 hover:text-white disabled:opacity-50"
                    >
                      <Download className="h-3.5 w-3.5" />
                      Baixar HTML
                    </button>
                  </div>
                </div>

                {savedNotice && (
                  <p className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200 break-all">
                    {savedNotice}
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
