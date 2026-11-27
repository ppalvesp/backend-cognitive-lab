import Link from "next/link";
import {
  ArrowRight,
  Brain,
  Code2,
  Compass,
  Gauge,
  Laptop,
  Layers,
  Repeat,
  Smartphone,
  Sprout,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { HomeOnboardingButton } from "@/components/onboarding/HomeOnboardingButton";
import { InfrastructureStatus } from "@/components/system/InfrastructureStatus";

const PHASES = [
  {
    n: 0,
    title: "Fundações Mentais",
    note: "Aquecimento leve, sem jargão",
    zero: true,
  },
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

export default function HomePage() {
  return (
    <AppShell>
      <div className="space-y-12">
        {/* ── Hero ───────────────────────────────────────────────────── */}
        <section className="space-y-6 pt-2">
          <p className="text-xs font-medium text-accent">
            Backend Developer Roadmap 2026
          </p>
          <h1 className="max-w-3xl text-3xl font-semibold leading-[1.15] tracking-tight text-slate-50 sm:text-5xl">
            Aprenda backend do jeito que o cérebro realmente aprende.
          </h1>
          <p className="max-w-2xl text-base leading-relaxed text-slate-400">
            Pré-teste, exemplos graduais, autoexplicação e revisão espaçada.
            Sessões profundas no desktop, micro-revisões no celular.
          </p>
          <div className="flex flex-wrap gap-3">
            <HomeOnboardingButton />
            <Link
              href="/roadmap"
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-line-strong px-5 text-sm font-medium text-slate-200 transition-colors hover:bg-white/5"
            >
              Ver mapa de estudo
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>

        {/* ── Trilha de fases ────────────────────────────────────────── */}
        <section aria-labelledby="phases-heading" className="space-y-4">
          <div className="flex items-end justify-between">
            <h2
              id="phases-heading"
              className="text-lg font-semibold tracking-tight text-slate-50"
            >
              A trilha em seis fases
            </h2>
            <Link
              href="/roadmap"
              className="text-xs font-medium text-accent hover:underline"
            >
              Abrir mapa
            </Link>
          </div>

          <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {PHASES.map((phase) => (
              <li
                key={phase.n}
                className={`flex items-start gap-4 rounded-2xl border p-4 ${
                  "zero" in phase && phase.zero
                    ? "border-emerald-400/20 bg-emerald-400/[0.05]"
                    : "border-line bg-surface"
                }`}
              >
                <span
                  className={`num flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-sm font-semibold ${
                    "zero" in phase && phase.zero
                      ? "bg-emerald-400/15 text-emerald-300"
                      : "bg-white/5 text-slate-300"
                  }`}
                >
                  {"zero" in phase && phase.zero ? (
                    <Sprout className="h-4 w-4" />
                  ) : (
                    phase.n
                  )}
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-slate-100">
                    {phase.title}
                  </p>
                  <p className="text-xs text-slate-500">{phase.note}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        {/* ── Dois modos de estudo ───────────────────────────────────── */}
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-2 rounded-2xl border border-line bg-surface p-5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-400">
              <Laptop className="h-4 w-4 text-accent" />
              Desktop · 30–60 min
            </div>
            <p className="text-base font-semibold text-slate-50">
              Construção profunda
            </p>
            <p className="text-sm leading-relaxed text-slate-400">
              Mapa de estudo, exemplos no editor e desafios de debug em modo
              foco.
            </p>
          </div>
          <div className="space-y-2 rounded-2xl border border-line bg-surface p-5">
            <div className="flex items-center gap-2 text-xs font-medium text-slate-400">
              <Smartphone className="h-4 w-4 text-accent" />
              Mobile · 3–10 min
            </div>
            <p className="text-base font-semibold text-slate-50">
              Revisão com uma mão
            </p>
            <p className="text-sm leading-relaxed text-slate-400">
              Fila intercalada, confiança antes do gabarito e funcionamento
              offline.
            </p>
          </div>
        </section>

        {/* ── Ciência ────────────────────────────────────────────────── */}
        <section aria-labelledby="science-heading" className="space-y-4">
          <h2
            id="science-heading"
            className="text-lg font-semibold tracking-tight text-slate-50"
          >
            Baseado em ciência cognitiva
          </h2>
          <ul className="grid grid-cols-2 gap-3 lg:grid-cols-3">
            {PILLARS.map((p) => {
              const Icon = p.icon;
              return (
                <li
                  key={p.title}
                  className="flex items-start gap-3 rounded-2xl border border-line bg-surface p-4"
                >
                  <Icon className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
                  <div>
                    <p className="text-sm font-medium text-slate-100">
                      {p.title}
                    </p>
                    <p className="text-[11px] text-slate-500">{p.cite}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </section>

        {/* ── Status técnico recolhido ───────────────────────────────── */}
        <details className="group rounded-2xl border border-line">
          <summary className="flex cursor-pointer list-none items-center justify-between px-5 py-3.5 text-xs font-medium text-slate-400 transition-colors hover:text-slate-200">
            Status do sistema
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
    </AppShell>
  );
}
