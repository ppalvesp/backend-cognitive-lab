"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, Check, Compass, Rocket, Sprout, X } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import type { ExperienceLevel } from "@/lib/types";

const LEVEL_OPTIONS: {
  value: ExperienceLevel;
  title: string;
  tagline: string;
  description: string;
  icon: typeof Sprout;
  chip?: string;
}[] = [
  {
    value: "zero",
    title: "Nunca programei",
    tagline: "Começar do zero",
    description:
      "Sem pressa e sem jargão. Você começa pela Fase 0, com analogias do dia a dia e um tutor paciente.",
    icon: Sprout,
    chip: "Começa pela Fase 0",
  },
  {
    value: "beginner",
    title: "Já mexi um pouco",
    tagline: "Iniciante",
    description:
      "Conheço variáveis e condições. Quero entender redes, HTTP, DNS e construir minhas primeiras APIs.",
    icon: Compass,
    chip: "Começa pela Fase 1",
  },
  {
    value: "intermediate",
    title: "Já programo",
    tagline: "Migrando para Backend",
    description:
      "Escrevo código no dia a dia e quero ir direto a bancos de dados, arquitetura, escala e IA.",
    icon: Rocket,
    chip: "Acesso às Fases 1 a 5",
  },
];

export function OnboardingDiagnosticModal() {
  const router = useRouter();
  const { user, isOnboardingOpen, closeOnboarding, configureExperienceLevel } =
    useAuth();

  const [selected, setSelected] = useState<ExperienceLevel>("zero");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user?.experience_level) {
      setSelected(user.experience_level);
    }
  }, [user?.experience_level]);

  useEffect(() => {
    if (!isOnboardingOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeOnboarding();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOnboardingOpen, closeOnboarding]);

  if (!isOnboardingOpen) return null;

  const handleConfirm = async () => {
    setSaving(true);
    setError(null);
    try {
      const result = await configureExperienceLevel(selected);
      closeOnboarding();
      if (result.recommended_phase === 0) {
        router.push("/roadmap?phase=0");
      } else {
        router.push("/roadmap");
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao salvar diagnóstico"
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="onboarding-modal-title"
      data-testid="onboarding-diagnostic-modal"
      className="fixed inset-0 z-50 flex items-end justify-center bg-canvas/80 backdrop-blur-sm sm:items-center sm:p-6"
      onClick={closeOnboarding}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="relative max-h-[92dvh] w-full max-w-xl overflow-y-auto rounded-t-3xl border border-line-strong bg-overlay p-6 shadow-2xl shadow-black/40 sm:rounded-3xl sm:p-8"
      >
        <button
          type="button"
          aria-label="Fechar diagnóstico"
          onClick={closeOnboarding}
          className="absolute right-4 top-4 flex h-9 w-9 items-center justify-center rounded-full text-slate-400 transition-colors hover:bg-white/10 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>

        <div className="space-y-2 pr-10">
          <p className="text-xs font-medium text-emerald-300">
            Bem-vindo(a) 👋
          </p>
          <h2
            id="onboarding-modal-title"
            className="text-2xl font-semibold tracking-tight text-slate-50"
          >
            Por onde você quer começar?
          </h2>
          <p className="text-sm leading-relaxed text-slate-400">
            Não existe resposta errada. Escolha o que mais combina com você e
            ajustamos o mapa, as analogias e o tom do tutor. Dá para mudar
            depois no seu perfil.
          </p>
        </div>

        <div
          role="radiogroup"
          aria-label="Nível de experiência"
          className="mt-6 space-y-3"
        >
          {LEVEL_OPTIONS.map((opt) => {
            const Icon = opt.icon;
            const active = selected === opt.value;
            const isZero = opt.value === "zero";
            return (
              <button
                key={opt.value}
                type="button"
                role="radio"
                aria-checked={active}
                data-testid={`onboarding-choice-${opt.value}`}
                onClick={() => setSelected(opt.value)}
                className={`flex w-full items-start gap-4 rounded-2xl border p-4 text-left transition-colors ${
                  active
                    ? isZero
                      ? "border-emerald-400/50 bg-emerald-400/10"
                      : "border-accent/60 bg-accent/10"
                    : "border-line bg-surface/60 hover:border-line-strong hover:bg-surface"
                }`}
              >
                <span
                  className={`mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                    isZero
                      ? "bg-emerald-400/15 text-emerald-300"
                      : "bg-accent/15 text-accent"
                  }`}
                >
                  <Icon className="h-5 w-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="text-[15px] font-semibold text-slate-50">
                      {opt.title}
                    </span>
                    <span className="text-xs text-slate-500">
                      {opt.tagline}
                    </span>
                  </span>
                  <span className="mt-1 block text-[13px] leading-relaxed text-slate-400">
                    {opt.description}
                  </span>
                  {opt.chip && (
                    <span
                      className={`mt-2 inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                        isZero
                          ? "border-emerald-400/25 text-emerald-300"
                          : "border-line text-slate-400"
                      }`}
                    >
                      {opt.chip}
                    </span>
                  )}
                </span>
                <span
                  className={`mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                    active
                      ? isZero
                        ? "border-emerald-400 bg-emerald-400 text-canvas"
                        : "border-accent bg-accent text-canvas"
                      : "border-line-strong"
                  }`}
                >
                  {active && <Check className="h-3 w-3" strokeWidth={3} />}
                </span>
              </button>
            );
          })}
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-rose-400/25 bg-rose-400/10 p-3 text-xs text-rose-200">
            {error}
          </div>
        )}

        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end sm:gap-3">
          <button
            type="button"
            onClick={closeOnboarding}
            className="h-11 rounded-xl px-4 text-sm font-medium text-slate-400 transition-colors hover:text-white"
          >
            Agora não
          </button>
          <button
            type="button"
            disabled={saving}
            data-testid="onboarding-confirm-btn"
            onClick={handleConfirm}
            className="inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-lg shadow-accent-strong/20 transition-colors hover:bg-indigo-500 disabled:opacity-60"
          >
            {saving
              ? "Preparando sua trilha..."
              : selected === "zero"
                ? "Começar pela Fase 0"
                : "Abrir meu mapa"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
