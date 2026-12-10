"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  Compass,
  Download,
  GitBranch,
  Rocket,
  RotateCcw,
  ShieldCheck,
  Sprout,
  X,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { DesktopSettingsCard } from "@/components/profile/DesktopSettingsCard";
import { exportStudyNotebook } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { ExperienceLevel } from "@/lib/types";

const LEVEL_CARDS: {
  value: ExperienceLevel;
  label: string;
  sub: string;
  icon: typeof Sprout;
}[] = [
  {
    value: "zero",
    label: "Partindo do Zero (Fase 0)",
    sub: "Nunca programei — analogias do dia a dia + tutor paciente",
    icon: Sprout,
  },
  {
    value: "beginner",
    label: "Iniciante (Fase 1)",
    sub: "Já conheço lógica básica — começar em Internet & HTTP",
    icon: Compass,
  },
  {
    value: "intermediate",
    label: "Intermediário",
    sub: "Já programo — foco direto em arquitetura, banco e IA",
    icon: Rocket,
  },
];

export default function ProfilePage() {
  const {
    user,
    token,
    quickStartSession,
    configureExperienceLevel,
    resetProfile,
    openOnboarding,
  } = useAuth();
  const [busy, setBusy] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<
    "markdown" | "pdf" | null
  >(null);
  const [guidanceMsg, setGuidanceMsg] = useState<string | null>(null);
  const [recommendedSlug, setRecommendedSlug] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [resetModalOpen, setResetModalOpen] = useState(false);
  const [resetConfirmText, setResetConfirmText] = useState("");
  const [resetting, setResetting] = useState(false);
  const [resetSuccessMsg, setResetSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!resetModalOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !resetting) {
        setResetModalOpen(false);
        setResetConfirmText("");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [resetModalOpen, resetting]);

  const handleLevelSwitch = async (level: ExperienceLevel) => {
    setBusy(true);
    setError(null);
    setResetSuccessMsg(null);
    try {
      const res = await configureExperienceLevel(level);
      setGuidanceMsg(res.guidance_message);
      setRecommendedSlug(res.recommended_start_slug);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao atualizar nível");
    } finally {
      setBusy(false);
    }
  };

  const isResetConfirmed = resetConfirmText.trim().toUpperCase() === "REDEFINIR";

  const handleConfirmReset = async () => {
    if (!isResetConfirmed || resetting) return;
    setResetting(true);
    setError(null);
    try {
      await resetProfile();
      setGuidanceMsg(null);
      setRecommendedSlug(null);
      setResetModalOpen(false);
      setResetConfirmText("");
      setResetSuccessMsg(
        "Perfil redefinido! Todo o histórico de tentativas, revisões FSRS e horas do calendário foi zerado."
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao redefinir perfil"
      );
    } finally {
      setResetting(false);
    }
  };

  const handleExportNotebook = async (format: "markdown" | "pdf") => {
    setExportingFormat(format);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const { blob, filename } = await exportStudyNotebook(format, activeToken);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Erro ao exportar Caderno de Estudos"
      );
    } finally {
      setExportingFormat(null);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-2xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-white">
            Perfil & Diagnóstico de Aprendizagem
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Configure seu nível atual para adaptar o ponto de partida (incluindo
            a Fase 0 para quem nunca programou), as metas do calendário e o tom
            pedagógico do Tutor IA.
          </p>
        </div>

        {/* Always-accessible Experience Level Diagnostic / Settings */}
        <section
          data-testid="profile-experience-selector"
          className="space-y-4 rounded-2xl border border-line bg-surface p-5 sm:p-6"
        >
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-slate-50">
              Nível de Experiência
            </h2>
            <p className="text-xs text-slate-400">
              Escolha a qualquer momento como prefere ser guiado na plataforma:
            </p>
          </div>

          <div className="grid grid-cols-1 gap-2.5">
            {LEVEL_CARDS.map((item) => {
              const Icon = item.icon;
              const isCurrent = user?.experience_level === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  disabled={busy}
                  data-testid={`profile-level-${item.value}`}
                  onClick={() => void handleLevelSwitch(item.value)}
                  className={`flex items-center justify-between gap-3 rounded-xl border p-4 text-left transition-colors cursor-pointer disabled:opacity-60 ${
                    isCurrent
                      ? "border-emerald-400/60 bg-emerald-500/12 text-emerald-100"
                      : "border-line bg-canvas/60 text-slate-300 hover:border-line-strong hover:bg-canvas"
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <Icon className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                    <div>
                      <p className="text-xs sm:text-sm font-bold text-white">
                        {item.label}
                      </p>
                      <p className="text-xs text-slate-400">{item.sub}</p>
                    </div>
                  </div>
                  {isCurrent && (
                    <span className="shrink-0 rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
                      Ativo
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          {guidanceMsg && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-500/40 bg-emerald-950/30 p-3.5 text-xs text-emerald-100">
              <span>{guidanceMsg}</span>
              {recommendedSlug && (
                <Link
                  href={`/study/${recommendedSlug}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-bold text-white hover:bg-emerald-500"
                >
                  Ir para {recommendedSlug}
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          )}
        </section>

        <section
          data-testid="profile-study-notebook-card"
          className="space-y-4 rounded-2xl border border-line bg-surface p-6"
        >
          <div className="flex items-start gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-indigo-500/15 text-indigo-300">
              <BookOpenCheck className="h-5 w-5" />
            </div>
            <div className="space-y-1">
              <p className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
                Revisão Offline &amp; Portfólio de Aprendizado
              </p>
              <h2 className="text-base font-bold text-white">
                Caderno de Estudos Exportável (PDF / Markdown)
              </h2>
              <p className="text-xs leading-relaxed text-slate-400">
                Consolide em um único documento todos os Fundamentos do Zero das subfases estudadas, seus Resumos Cegos escritos de memória e suas dúvidas anotadas.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={exportingFormat !== null}
              data-testid="profile-export-notebook-pdf-btn"
              onClick={() => void handleExportNotebook("pdf")}
              className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
            >
              <Download className="h-4 w-4" />
              {exportingFormat === "pdf"
                ? "Gerando PDF..."
                : "Exportar Caderno de Estudos (PDF)"}
            </button>
            <button
              type="button"
              disabled={exportingFormat !== null}
              data-testid="profile-export-notebook-md-btn"
              onClick={() => void handleExportNotebook("markdown")}
              className="inline-flex h-10 items-center gap-2 rounded-xl border border-line-strong bg-canvas px-4 text-xs font-medium text-slate-200 transition-colors hover:border-accent hover:text-white disabled:opacity-50"
            >
              <Download className="h-4 w-4 text-accent" />
              {exportingFormat === "markdown"
                ? "Exportando..."
                : "Baixar em Markdown (.md)"}
            </button>
          </div>
        </section>

        <section className="space-y-3 rounded-2xl border border-line bg-surface p-6">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-500/15 text-emerald-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
                Modo Pessoal Local · Sem Login
              </p>
              <h2 className="text-base font-bold text-white">
                {user?.name ?? "Estudante Local"}
              </h2>
              <p className="text-xs text-slate-400">
                Progresso, revisões FSRS e calendário salvos direto no banco
                local embarcado.
              </p>
            </div>
          </div>

          <p className="flex items-center gap-2 border-t border-line pt-3 text-xs text-slate-400">
            <GitBranch className="h-3.5 w-3.5 text-accent shrink-0" />
            <span>
              Fluxo multiusuário com login/JWT preservado na branch{" "}
              <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-indigo-200">
                feature/multi-user-auth
              </code>
              .
            </span>
          </p>
        </section>

        <DesktopSettingsCard />

        {resetSuccessMsg && (
          <div
            data-testid="reset-profile-success"
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-500/40 bg-emerald-950/30 p-4 text-xs text-emerald-100"
          >
            <span className="inline-flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              {resetSuccessMsg}
            </span>
            <button
              type="button"
              onClick={openOnboarding}
              className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white transition-colors hover:bg-emerald-500"
            >
              Refazer Diagnóstico
            </button>
          </div>
        )}

        {/* Danger Zone: Reset Profile with explicit confirmation */}
        <section
          data-testid="profile-danger-zone"
          className="flex flex-col gap-4 rounded-2xl border border-rose-500/25 bg-surface p-6 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="space-y-1">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-rose-200">
              <AlertTriangle className="h-4 w-4 text-rose-400" />
              Redefinir Perfil e Progresso
            </h2>
            <p className="text-xs leading-relaxed text-slate-400">
              Zera suas tentativas, cards FSRS, horas registradas no calendário e
              retorna o nível ao ponto de partida inicial.
            </p>
          </div>

          <button
            type="button"
            data-testid="open-reset-profile-btn"
            onClick={() => {
              setResetConfirmText("");
              setResetModalOpen(true);
            }}
            className="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 text-xs font-semibold text-rose-200 transition-colors hover:border-rose-400 hover:bg-rose-500/20"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Redefinir Perfil
          </button>
        </section>
      </div>

      {/* Anti-misclick Confirmation Modal */}
      {resetModalOpen && (
        <div
          data-testid="reset-profile-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby="reset-profile-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 px-4 backdrop-blur-sm"
          onClick={(e) => {
            if (e.target === e.currentTarget && !resetting) {
              setResetModalOpen(false);
              setResetConfirmText("");
            }
          }}
        >
          <div className="w-full max-w-md space-y-4 rounded-2xl border border-rose-500/35 bg-overlay p-6 shadow-2xl shadow-black/70">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-rose-500/15 text-rose-400">
                  <AlertTriangle className="h-5 w-5" />
                </span>
                <div>
                  <h3
                    id="reset-profile-modal-title"
                    className="text-base font-bold text-white"
                  >
                    Confirmar Redefinição do Perfil
                  </h3>
                  <p className="text-xs text-slate-400">
                    Esta ação não pode ser desfeita.
                  </p>
                </div>
              </div>
              <button
                type="button"
                disabled={resetting}
                onClick={() => {
                  setResetModalOpen(false);
                  setResetConfirmText("");
                }}
                aria-label="Fechar confirmação"
                className="rounded-lg p-1 text-slate-400 transition-colors hover:bg-white/5 hover:text-slate-100 disabled:opacity-50"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="rounded-xl border border-rose-500/25 bg-rose-950/25 p-3.5 text-xs leading-relaxed text-rose-100">
              Todos os seus módulos concluídos, histórico de tentativas,
              agendamentos de revisão FSRS e sessões registradas no calendário
              serão apagados permanentemente.
            </div>

            <div className="space-y-2">
              <label
                htmlFor="reset-confirm-input"
                className="block text-xs font-medium text-slate-300"
              >
                Para evitar cliques acidentais, digite{" "}
                <code className="rounded bg-surface px-1.5 py-0.5 font-mono font-bold text-rose-300">
                  REDEFINIR
                </code>{" "}
                abaixo:
              </label>
              <input
                id="reset-confirm-input"
                type="text"
                autoFocus
                value={resetConfirmText}
                onChange={(e) => setResetConfirmText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && isResetConfirmed) {
                    e.preventDefault();
                    void handleConfirmReset();
                  }
                }}
                data-testid="reset-confirm-input"
                placeholder="Digite REDEFINIR"
                className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 font-mono text-xs text-slate-100 placeholder:text-slate-600 focus:border-rose-400 focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={resetting}
                data-testid="cancel-reset-profile-btn"
                onClick={() => {
                  setResetModalOpen(false);
                  setResetConfirmText("");
                }}
                className="inline-flex h-10 items-center justify-center rounded-xl border border-line px-4 text-xs font-semibold text-slate-300 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                disabled={!isResetConfirmed || resetting}
                data-testid="confirm-reset-profile-btn"
                onClick={() => void handleConfirmReset()}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-xl bg-rose-600 px-4 text-xs font-semibold text-white transition-colors hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <RotateCcw
                  className={`h-3.5 w-3.5 ${resetting ? "animate-spin" : ""}`}
                />
                {resetting ? "Redefinindo..." : "Confirmar Redefinição"}
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
