"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  BarChart3,
  BookOpenCheck,
  Brain,
  CalendarDays,
  Clock,
  Code2,
  Compass,
  Flame,
  Gauge,
  Layers,
  Play,
  Repeat,
  Sprout,
} from "lucide-react";
import { InfrastructureStatus } from "@/components/system/InfrastructureStatus";
import {
  fetchRetentionDashboard,
  fetchRoadmapGraph,
  fetchStudyCalendar,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  RetentionDashboardResponse,
  RoadmapGraphResponse,
  StudyCalendarResponse,
} from "@/lib/types";

interface LastStudyRecord {
  slug: string;
  title: string;
  phase: number;
  stageIndex: number;
  stageLabel: string;
  updatedAt: string;
}

const PHASES = [
  { n: 0, title: "Fundações Mentais", note: "Aquecimento leve, sem jargão", zero: true },
  { n: 1, title: "Base da Web e Ferramentas", note: "Internet, HTTP, DNS" },
  { n: 2, title: "Dados, APIs e Segurança", note: "O núcleo empregável" },
  { n: 3, title: "Qualidade e Produção", note: "Testes, cache, deploy" },
  { n: 4, title: "Arquitetura e Escala", note: "Mensageria e resiliência" },
  { n: 5, title: "IA no Backend", note: "LLMs, RAG e agentes" },
] as const;

const PILLARS = [
  { title: "Pré-teste", cite: "Richland et al., 2009", icon: Compass },
  { title: "Exemplos graduais", cite: "Sweller, 1988", icon: Code2 },
  { title: "Autoexplicação", cite: "Chi et al., 1994", icon: Brain },
  { title: "Repetição espaçada", cite: "Cepeda et al., 2006", icon: Repeat },
  { title: "Prática intercalada", cite: "Rohrer & Taylor, 2007", icon: Layers },
  { title: "Calibração", cite: "Dunlosky et al., 2013", icon: Gauge },
] as const;

function formatHours(hours: number): string {
  return `${hours.toLocaleString("pt-BR", {
    minimumFractionDigits: hours % 1 === 0 ? 0 : 1,
    maximumFractionDigits: 1,
  })}h`;
}

export function PersonalCockpit() {
  const { user, token, openOnboarding } = useAuth();
  const [lastStudy, setLastStudy] = useState<LastStudyRecord | null>(null);
  const [calendar, setCalendar] = useState<StudyCalendarResponse | null>(null);
  const [dashboard, setDashboard] = useState<RetentionDashboardResponse | null>(
    null
  );
  const [roadmap, setRoadmap] = useState<RoadmapGraphResponse | null>(null);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem("bcl_last_study_v1");
      if (raw) {
        setLastStudy(JSON.parse(raw) as LastStudyRecord);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const activeToken = token ?? "local-single-user";

    Promise.allSettled([
      fetchStudyCalendar({ token: activeToken, signal: controller.signal }),
      fetchRetentionDashboard(activeToken, controller.signal),
      fetchRoadmapGraph(activeToken, controller.signal),
    ]).then(([calRes, dashRes, mapRes]) => {
      if (controller.signal.aborted) return;
      if (calRes.status === "fulfilled") setCalendar(calRes.value);
      if (dashRes.status === "fulfilled") setDashboard(dashRes.value);
      if (mapRes.status === "fulfilled") setRoadmap(mapRes.value);
    });

    return () => controller.abort();
  }, [token]);

  const nodesBySlug = new Map(
    (roadmap?.nodes ?? []).map((node) => [node.slug, node])
  );
  const lastStudyNode = lastStudy ? nodesBySlug.get(lastStudy.slug) : undefined;
  const isLastStudyMastered = lastStudyNode?.mastery_status === "mastered";

  // Find next uncompleted node with available content in phase order
  const nextAvailableNode = (() => {
    const nodes = roadmap?.nodes ?? [];
    if (nodes.length === 0) return null;
    const minPhase = user?.experience_level === "zero" ? 0 : 1;
    return (
      nodes.find(
        (n) =>
          n.phase >= minPhase &&
          n.available_units_count > 0 &&
          n.mastery_status !== "mastered"
      ) ??
      nodes.find(
        (n) => n.available_units_count > 0 && n.mastery_status !== "mastered"
      ) ??
      null
    );
  })();

  const fallbackSlug =
    nextAvailableNode?.slug ??
    roadmap?.recommended_start_slug ??
    (user?.experience_level === "zero" ? "web-real-life" : "internet-basics");
  const fallbackTitle =
    nextAvailableNode?.title ??
    (fallbackSlug === "web-real-life"
      ? "0.1 Como a Web Funciona na Vida Real"
      : "1.1 Como a Internet Funciona (TCP/IP & Sockets)");

  const shouldResumeLastStudy = Boolean(lastStudy && !isLastStudyMastered);
  const resumeSlug = shouldResumeLastStudy ? lastStudy!.slug : fallbackSlug;
  const resumeTitle = shouldResumeLastStudy ? lastStudy!.title : fallbackTitle;
  const resumeSubtitle = shouldResumeLastStudy
    ? `Fase ${lastStudy!.phase} · Última etapa: ${lastStudy!.stageLabel}`
    : isLastStudyMastered && nextAvailableNode
      ? `✓ "${lastStudy!.title}" concluído (100%) · Próximo módulo da Fase ${nextAvailableNode.phase}`
      : nextAvailableNode
        ? `Fase ${nextAvailableNode.phase} · Próximo módulo recomendado do seu roadmap`
        : user?.experience_level === "zero"
          ? "Fase 0 · Ponto de partida recomendado para quem está começando do zero"
          : "Fase 1 · Próximo módulo recomendado do seu roadmap";

  const dailyGoal = calendar?.recommendations.daily;
  const dueCount = dashboard?.due_now_count ?? 0;
  const streakDays = calendar?.summary.streak_days ?? 0;

  // Last 7 days mini activity strip from calendar
  const last7Days = (() => {
    if (!calendar) return [];
    const todayIdx = calendar.days.findIndex((d) => d.date === calendar.today);
    if (todayIdx === -1) return calendar.days.slice(-7);
    const start = Math.max(0, todayIdx - 6);
    return calendar.days.slice(start, todayIdx + 1);
  })();

  const phasePctMap = new Map<number, number>(
    (dashboard?.phase_progress ?? []).map((p) => [p.phase, p.completion_pct])
  );

  return (
    <div className="space-y-8" data-testid="personal-cockpit">
      {/* ── Saudação & Hero Cockpit ("Continuar de onde parou") ─────────────── */}
      <section className="surface-elevated relative overflow-hidden rounded-2xl border border-line bg-surface p-6 sm:p-8">
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200">
                <BookOpenCheck className="h-3.5 w-3.5 text-accent" />
                Seu estudo de hoje
              </span>
              {user?.experience_level === "zero" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                  <Sprout className="h-3 w-3" />
                  Modo Zero · Fase 0 ativa
                </span>
              )}
            </div>

            <div className="space-y-1">
              <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
                {resumeTitle}
              </h1>
              <p className="text-sm text-slate-400">{resumeSubtitle}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Link
              href={`/study/${resumeSlug}`}
              data-testid="cockpit-continue-btn"
              className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500"
            >
              <Play className="h-4 w-4" />
              {shouldResumeLastStudy
                ? "Continuar estudo"
                : isLastStudyMastered
                  ? "Ir para o próximo módulo"
                  : "Começar agora"}
            </Link>
            <Link
              href="/roadmap"
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-line-strong px-4 text-sm font-medium text-slate-200 transition-colors hover:bg-white/5"
            >
              Mapa completo
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </section>

      {/* ── 3 Indicadores Vivos do Dia ─────────────────────────────────────── */}
      <section
        aria-label="Resumo do dia"
        className="grid grid-cols-1 gap-4 md:grid-cols-3"
      >
        {/* Card 1: Meta Diária de Horas */}
        <Link
          href="/calendar"
          data-testid="cockpit-daily-goal-card"
          className="surface-elevated group flex flex-col justify-between gap-4 rounded-2xl border border-line bg-surface p-5 transition-colors hover:border-line-strong"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Clock className="h-3.5 w-3.5 text-accent" />
              Meta diária de estudo
            </span>
            <span className="num text-indigo-200">
              {dailyGoal ? `${Math.round(dailyGoal.progress_pct)}%` : "—"}
            </span>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-baseline gap-1.5">
              <span className="num text-3xl font-semibold text-slate-50">
                {dailyGoal ? formatHours(dailyGoal.actual_hours) : "0h"}
              </span>
              <span className="num text-xs text-slate-500">
                / {dailyGoal ? formatHours(dailyGoal.recommended_hours) : "1h"}{" "}
                hoje
              </span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
              <div
                className="h-full rounded-full bg-accent transition-all duration-300"
                style={{
                  width: `${Math.min(100, dailyGoal?.progress_pct ?? 0)}%`,
                }}
              />
            </div>
          </div>

          <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 transition-colors group-hover:text-indigo-200">
            <CalendarDays className="h-3.5 w-3.5" />
            Abrir calendário e metas
            <ArrowRight className="h-3 w-3" />
          </span>
        </Link>

        {/* Card 2: Revisões FSRS de Hoje */}
        <Link
          href="/review"
          data-testid="cockpit-review-card"
          className="surface-elevated group flex flex-col justify-between gap-4 rounded-2xl border border-line bg-surface p-5 transition-colors hover:border-line-strong"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Repeat className="h-3.5 w-3.5 text-sky-400" />
              Revisão FSRS de hoje
            </span>
            <span className="num text-slate-500">3–5 min</span>
          </div>

          <div>
            <p className="num text-3xl font-semibold text-slate-50">
              {dueCount}{" "}
              <span className="font-sans text-sm font-normal text-slate-400">
                {dueCount === 1 ? "card pendente" : "cards pendentes"}
              </span>
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {dueCount > 0
                ? "Fila intercalada pronta para fortalecer sua retenção."
                : "Fila em dia! Você pode revisar cards novos quando quiser."}
            </p>
          </div>

          <span className="inline-flex items-center gap-1 text-xs font-medium text-sky-300 transition-colors group-hover:text-sky-200">
            Iniciar revisão intercalada
            <ArrowRight className="h-3 w-3" />
          </span>
        </Link>

        {/* Card 3: Sequência (Streak) + Últimos 7 dias */}
        <Link
          href="/dashboard"
          data-testid="cockpit-streak-card"
          className="surface-elevated group flex flex-col justify-between gap-4 rounded-2xl border border-line bg-surface p-5 transition-colors hover:border-line-strong"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Flame className="h-3.5 w-3.5 text-amber-400" />
              Sequência atual
            </span>
            <span className="num text-slate-500">
              Melhor: {calendar?.summary.best_streak_days ?? 0}d
            </span>
          </div>

          <div className="space-y-2.5">
            <p className="num text-3xl font-semibold text-slate-50">
              {streakDays}{" "}
              <span className="font-sans text-sm font-normal text-slate-400">
                {streakDays === 1 ? "dia seguido" : "dias seguidos"}
              </span>
            </p>

            {last7Days.length > 0 && (
              <div className="flex items-center gap-1.5">
                {last7Days.map((d) => (
                  <span
                    key={d.date}
                    title={`${d.date}: ${d.total_minutes} min`}
                    className={`h-2.5 flex-1 rounded-full ${
                      d.total_minutes > 0
                        ? "bg-emerald-400/80"
                        : "bg-white/[0.08]"
                    }`}
                  />
                ))}
              </div>
            )}
          </div>

          <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 transition-colors group-hover:text-indigo-200">
            <BarChart3 className="h-3.5 w-3.5" />
            Ver curva de retenção
            <ArrowRight className="h-3 w-3" />
          </span>
        </Link>
      </section>

      {/* ── Trilha de 6 Fases com Progresso Real ───────────────────────────── */}
      <section aria-labelledby="phases-heading" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2
              id="phases-heading"
              className="text-base font-semibold tracking-tight text-slate-50"
            >
              Progresso nas 6 fases do Roadmap 2026
            </h2>
            <p className="text-xs text-slate-500">
              Clique em qualquer fase para explorar os módulos no mapa.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={openOnboarding}
              className="text-xs font-medium text-slate-400 transition-colors hover:text-indigo-200"
            >
              Ajustar ponto de partida
            </button>
            <Link
              href="/roadmap"
              className="text-xs font-medium text-accent hover:underline"
            >
              Abrir mapa
            </Link>
          </div>
        </div>

        <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {PHASES.map((phase) => {
            const pct = phasePctMap.get(phase.n) ?? 0;
            const isZero = "zero" in phase && phase.zero;
            return (
              <li key={phase.n}>
                <Link
                  href={phase.n === 0 ? "/roadmap?phase=0" : "/roadmap"}
                  className={`surface-elevated flex flex-col gap-3 rounded-2xl border p-4 transition-colors hover:border-line-strong ${
                    isZero
                      ? "border-emerald-400/20 bg-emerald-400/[0.05]"
                      : "border-line bg-surface"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0">
                      <span
                        className={`num flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-xs font-semibold ${
                          isZero
                            ? "bg-emerald-400/15 text-emerald-300"
                            : "bg-white/5 text-slate-300"
                        }`}
                      >
                        {isZero ? <Sprout className="h-4 w-4" /> : phase.n}
                      </span>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-slate-100">
                          {phase.title}
                        </p>
                        <p className="text-xs text-slate-500">{phase.note}</p>
                      </div>
                    </div>
                    <span className="num text-xs text-slate-400">
                      {Math.round(pct)}%
                    </span>
                  </div>
                  <div className="h-1 overflow-hidden rounded-full bg-white/[0.07]">
                    <div
                      className={`h-full rounded-full ${
                        isZero ? "bg-emerald-400" : "bg-accent"
                      }`}
                      style={{ width: `${Math.min(100, pct)}%` }}
                    />
                  </div>
                </Link>
              </li>
            );
          })}
        </ol>
      </section>

      {/* ── Referências Científicas & Status Recolhidos (uso diário limpo) ─── */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <details className="group rounded-2xl border border-line bg-surface/60">
          <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-xs font-medium text-slate-400 transition-colors hover:text-slate-200">
            Base científica do método (6 pilares)
            <span className="text-slate-600 group-open:hidden">mostrar</span>
            <span className="hidden text-slate-600 group-open:inline">
              ocultar
            </span>
          </summary>
          <ul className="grid grid-cols-2 gap-2.5 border-t border-line p-4">
            {PILLARS.map((p) => {
              const Icon = p.icon;
              return (
                <li
                  key={p.title}
                  className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas/60 p-3"
                >
                  <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
                  <div>
                    <p className="text-xs font-medium text-slate-100">
                      {p.title}
                    </p>
                    <p className="text-[10px] text-slate-500">{p.cite}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </details>

        <details className="group rounded-2xl border border-line bg-surface/60">
          <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-xs font-medium text-slate-400 transition-colors hover:text-slate-200">
            Status da infraestrutura local (API + PostgreSQL)
            <span className="text-slate-600 group-open:hidden">mostrar</span>
            <span className="hidden text-slate-600 group-open:inline">
              ocultar
            </span>
          </summary>
          <div className="border-t border-line p-4">
            <InfrastructureStatus />
          </div>
        </details>
      </div>
    </div>
  );
}
