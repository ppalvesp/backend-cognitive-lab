"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ArrowRight,
  Compass,
  LogOut,
  Rocket,
  ShieldCheck,
  Sprout,
  UserPlus,
  Zap,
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
  const {
    user,
    login,
    register,
    quickStartSession,
    configureExperienceLevel,
    logout,
  } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("register");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [registerLevel, setRegisterLevel] = useState<ExperienceLevel>("zero");
  const [busy, setBusy] = useState(false);
  const [guidanceMsg, setGuidanceMsg] = useState<string | null>(null);
  const [recommendedSlug, setRecommendedSlug] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "register") {
        await register(name, email, password, registerLevel);
      } else {
        await login(email, password);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na autenticação");
    } finally {
      setBusy(false);
    }
  };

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
            a Fase 0 para quem nunca programou) e o tom pedagógico da IA.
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

          {guidanceMsg && (
            <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/30 p-3.5 text-xs text-emerald-100 flex flex-wrap items-center justify-between gap-3">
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

        {user ? (
          <section className="space-y-5 rounded-2xl border border-emerald-500/30 bg-surface p-6">
            <div className="flex items-center gap-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-500/15 text-emerald-400">
                <ShieldCheck className="h-6 w-6" />
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
                  Sessão Autenticada · Nível: {user.experience_level}
                </p>
                <h2 className="text-lg font-bold text-white">{user.name}</h2>
                <p className="text-xs font-mono text-slate-400">{user.email}</p>
              </div>
            </div>

            <button
              type="button"
              onClick={logout}
              className="inline-flex items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-2.5 text-xs font-semibold text-rose-200 hover:bg-rose-950/60 cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
              Encerrar Sessão neste Dispositivo
            </button>
          </section>
        ) : (
          <section className="rounded-2xl border border-slate-800 bg-slate-900/80 p-6 space-y-5">
            <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-4">
              <div className="inline-flex rounded-xl bg-slate-950 p-1 border border-slate-800">
                <button
                  type="button"
                  onClick={() => setMode("register")}
                  className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold cursor-pointer ${
                    mode === "register"
                      ? "bg-indigo-600 text-white"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Criar Conta
                </button>
                <button
                  type="button"
                  onClick={() => setMode("login")}
                  className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold cursor-pointer ${
                    mode === "login"
                      ? "bg-indigo-600 text-white"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  Entrar
                </button>
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  setError(null);
                  try {
                    await quickStartSession("zero");
                  } catch (err) {
                    setError(
                      err instanceof Error ? err.message : "Erro ao criar conta"
                    );
                  } finally {
                    setBusy(false);
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/20 cursor-pointer"
              >
                <Zap className="h-3.5 w-3.5" />
                Conta Rápida (Modo Zero)
              </button>
            </div>

            {error && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-3 text-xs text-rose-200">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "register" && (
                <>
                  <div>
                    <label className="block text-xs font-medium text-slate-300 mb-1">
                      Nome
                    </label>
                    <input
                      type="text"
                      required
                      minLength={2}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Ex.: Ada Lovelace"
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-300 mb-1">
                      Ponto de partida inicial
                    </label>
                    <select
                      value={registerLevel}
                      onChange={(e) =>
                        setRegisterLevel(e.target.value as ExperienceLevel)
                      }
                      className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-indigo-500 focus:outline-none"
                    >
                      <option value="zero">
                        Partindo do Zero Absoluto (Desbloqueia Fase 0)
                      </option>
                      <option value="beginner">
                        Iniciante em Programação (Fase 1)
                      </option>
                      <option value="intermediate">
                        Intermediário (Fases 1 a 5)
                      </option>
                    </select>
                  </div>
                </>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">
                  E-mail
                </label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="voce@exemplo.dev"
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">
                  Senha (mínimo 8 caracteres)
                </label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={busy}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-500 disabled:opacity-60 cursor-pointer"
              >
                <UserPlus className="h-4 w-4" />
                {busy
                  ? "Processando..."
                  : mode === "register"
                    ? "Registrar e Iniciar Estudo"
                    : "Autenticar"}
              </button>
            </form>
          </section>
        )}
      </div>
    </AppShell>
  );
}
