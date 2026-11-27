"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ArrowRight,
  Compass,
  GitBranch,
  Rocket,
  ShieldCheck,
  Sprout,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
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
  const { user, configureExperienceLevel } = useAuth();
  const [busy, setBusy] = useState(false);
  const [guidanceMsg, setGuidanceMsg] = useState<string | null>(null);
  const [recommendedSlug, setRecommendedSlug] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleLevelSwitch = async (level: ExperienceLevel) => {
    setBusy(true);
    setError(null);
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
                Progresso, revisões FSRS e calendário salvos direto no PostgreSQL
                local.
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
      </div>
    </AppShell>
  );
}
