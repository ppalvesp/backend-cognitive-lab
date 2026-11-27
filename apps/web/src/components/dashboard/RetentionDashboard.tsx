"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CloudUpload,
  Flame,
  History,
  Laptop,
  Repeat,
  ShieldCheck,
  Smartphone,
  Snowflake,
} from "lucide-react";
import { AuthPromptBanner } from "@/components/auth/AuthPromptBanner";
import { usePwaStatus } from "@/components/pwa/PwaProvider";
import { fetchRetentionDashboard } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { RetentionCurvePoint, StudyHistoryItem } from "@/lib/types";

const CARD = "rounded-2xl border border-line bg-surface p-5";

/** Sequência e estudos de hoje calculados no cliente a partir do histórico já retornado. */
function computeStreak(history: StudyHistoryItem[]): {
  streak: number;
  todayCount: number;
} {
  const key = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  const days = new Set(history.map((h) => key(new Date(h.created_at))));
  const todayKey = key(new Date());
  const todayCount = history.filter(
    (h) => key(new Date(h.created_at)) === todayKey
  ).length;

  let streak = 0;
  const cursor = new Date();
  if (!days.has(key(cursor))) cursor.setDate(cursor.getDate() - 1);
  while (days.has(key(cursor))) {
    streak += 1;
    cursor.setDate(cursor.getDate() - 1);
  }
  return { streak, todayCount };
}

function CalibrationRing({ value }: { value: number }) {
  const radius = 26;
  const circumference = 2 * Math.PI * radius;
  const dash = (Math.max(0, Math.min(100, value)) / 100) * circumference;
  return (
    <svg
      viewBox="0 0 64 64"
      className="h-16 w-16 -rotate-90"
      role="img"
      aria-label={`Índice de calibração ${value} de 100`}
    >
      <circle
        cx="32"
        cy="32"
        r={radius}
        fill="none"
        stroke="rgba(255,255,255,0.08)"
        strokeWidth="6"
      />
      <circle
        cx="32"
        cy="32"
        r={radius}
        fill="none"
        stroke="#818cf8"
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={`${dash} ${circumference}`}
      />
    </svg>
  );
}

function RetentionCurveChart({ points }: { points: RetentionCurvePoint[] }) {
  if (points.length === 0) return null;

  const width = 560;
  const height = 200;
  const padX = 36;
  const padTop = 28;
  const padBottom = 28;
  const plotW = width - padX * 2;
  const plotH = height - padTop - padBottom;

  const coords = points.map((pt, idx) => {
    const x = padX + (idx / Math.max(1, points.length - 1)) * plotW;
    const pct = Math.max(0, Math.min(100, pt.estimated_retention_pct));
    const y = padTop + ((100 - pct) / 100) * plotH;
    return { ...pt, x, y };
  });

  const linePath = coords
    .map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(" ");
  const baseY = padTop + plotH;
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${baseY} L ${coords[0].x.toFixed(1)} ${baseY} Z`;
  const targetY = padTop + ((100 - 90) / 100) * plotH;

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Curva de retenção FSRS projetada para 30 dias"
        data-testid="retention-curve-svg"
        className="h-auto w-full min-w-[300px]"
      >
        <defs>
          <linearGradient id="retentionFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#818cf8" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#818cf8" stopOpacity="0" />
          </linearGradient>
        </defs>

        <line
          x1={padX}
          y1={targetY}
          x2={width - padX}
          y2={targetY}
          stroke="#34d399"
          strokeOpacity="0.55"
          strokeDasharray="4 5"
          strokeWidth="1"
        />

        <line
          x1={padX}
          y1={baseY}
          x2={width - padX}
          y2={baseY}
          stroke="rgba(255,255,255,0.08)"
        />

        <path d={areaPath} fill="url(#retentionFill)" />
        <path
          d={linePath}
          fill="none"
          stroke="#818cf8"
          strokeWidth="2.25"
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {coords.map((c) => (
          <g key={c.day_offset}>
            <circle
              cx={c.x}
              cy={c.y}
              r="4"
              fill="#0b0f17"
              stroke="#818cf8"
              strokeWidth="2"
            />
            <text
              x={c.x}
              y={c.y - 10}
              textAnchor="middle"
              className="fill-slate-200 text-[10px] font-semibold"
            >
              {c.estimated_retention_pct}%
            </text>
            <text
              x={c.x}
              y={height - 8}
              textAnchor="middle"
              className="fill-slate-500 text-[10px]"
            >
              {c.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

const CONFIDENCE_LABELS: Record<string, string> = {
  low: "Confiança baixa",
  medium: "Confiança média",
  high: "Confiança alta",
};

export function RetentionDashboard() {
  const { token } = useAuth();
  const { swRegistered, pendingSyncCount, syncOfflineGrades, isSyncing } =
    usePwaStatus();

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["retention-dashboard", token],
    queryFn: () => fetchRetentionDashboard(token!),
    enabled: Boolean(token),
  });

  if (!token) {
    return (
      <AuthPromptBanner contextLabel="seu Dashboard de Retenção e Calibração" />
    );
  }

  if (isLoading && !data) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((n) => (
          <div
            key={n}
            className="h-32 animate-pulse rounded-2xl border border-line bg-surface"
          />
        ))}
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="rounded-2xl border border-rose-400/25 bg-rose-400/10 p-5 text-sm text-rose-200">
        Erro ao carregar métricas: {(error as Error).message}
      </div>
    );
  }

  if (!data) return null;

  const { streak, todayCount } = computeStreak(data.recent_history);

  return (
    <div className="space-y-6" data-testid="retention-dashboard-root">
      {/* ── Hoje ──────────────────────────────────────────────────────── */}
      <section
        aria-label="Resumo de hoje"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <div className={`${CARD} flex flex-col justify-between gap-4`}>
          <div>
            <p className="text-xs text-slate-500">Revisões de hoje</p>
            <p className="num mt-2 text-4xl font-semibold text-slate-50">
              {data.due_now_count}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {data.active_cards_count} cards ativos · {todayCount} estudos
              hoje
            </p>
          </div>
          <Link
            href="/review"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-xl bg-sky-400/10 text-sm font-medium text-sky-300 transition-colors hover:bg-sky-400/20"
          >
            <Repeat className="h-4 w-4" />
            Revisar agora
          </Link>
        </div>

        <div className={`${CARD} flex flex-col justify-between gap-4`}>
          <div>
            <p className="text-xs text-slate-500">Sequência</p>
            <p className="num mt-2 flex items-baseline gap-2 text-4xl font-semibold text-slate-50">
              {streak}
              <span className="text-sm font-normal text-slate-500">
                {streak === 1 ? "dia" : "dias"}
              </span>
            </p>
          </div>
          <p className="flex items-center gap-2 text-xs text-slate-500">
            <Flame
              className={`h-4 w-4 ${streak > 0 ? "text-amber-300" : "text-slate-600"}`}
            />
            {streak > 0
              ? "Continue estudando para manter a chama."
              : "Estude hoje para iniciar sua sequência."}
          </p>
        </div>

        <div className={`${CARD} flex flex-col justify-between gap-4`}>
          <div>
            <p className="text-xs text-slate-500">Retenção estimada hoje</p>
            <p className="num mt-2 text-4xl font-semibold text-slate-50">
              {data.active_cards_count > 0
                ? `${data.average_retrievability_pct}%`
                : "—"}
            </p>
          </div>
          <p className="text-xs text-slate-500">
            Alvo ideal do FSRS:{" "}
            <span className="num text-emerald-300">90%</span>
          </p>
        </div>

        <div className={`${CARD} flex items-center justify-between gap-4`}>
          <div>
            <p className="text-xs text-slate-500">Calibração</p>
            <p className="num mt-2 text-4xl font-semibold text-slate-50">
              {data.calibration.calibration_index}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {data.calibration.illusion_of_competence_count} ilusões de
              competência
            </p>
          </div>
          <CalibrationRing value={data.calibration.calibration_index} />
        </div>
      </section>

      {/* ── Curva + calibração ────────────────────────────────────────── */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className={`${CARD} space-y-4 lg:col-span-7`}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-50">
                Curva de retenção (30 dias)
              </h2>
              <p className="text-xs text-slate-500">
                Projeção da sua memória se você não revisar nada.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
              <span className="h-px w-3 border-t border-dashed border-emerald-300" />
              Alvo FSRS 90%
            </span>
          </div>

          {data.active_cards_count > 0 ? (
            <RetentionCurveChart points={data.retention_curve} />
          ) : (
            <div className="space-y-2 rounded-xl border border-dashed border-line-strong p-6 text-center text-sm text-slate-400">
              <p>Nenhum card iniciado ainda.</p>
              <Link
                href="/study/internet-basics"
                className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
              >
                Começar um módulo <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          )}
        </div>

        <div className={`${CARD} space-y-4 lg:col-span-5`}>
          <div>
            <h2 className="text-base font-semibold text-slate-50">
              Acerto por nível de confiança
            </h2>
            <p className="text-xs text-slate-500">
              {data.calibration.total_attempts} tentativas · real vs. esperado
            </p>
          </div>

          <div className="space-y-4">
            {data.calibration.tiers.map((tier) => (
              <div key={tier.confidence_level} className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-200">
                    {CONFIDENCE_LABELS[tier.confidence_level]}{" "}
                    <span className="text-slate-500">({tier.attempts})</span>
                  </span>
                  <span className="num text-slate-400">
                    {tier.accuracy_pct}%{" "}
                    <span className="text-slate-600">
                      / {tier.expected_pct}%
                    </span>
                  </span>
                </div>
                <div className="relative h-2 overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-accent"
                    style={{ width: `${Math.min(100, tier.accuracy_pct)}%` }}
                  />
                  <span
                    className="absolute top-0 h-full w-px bg-emerald-300/70"
                    style={{ left: `${Math.min(100, tier.expected_pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ── Fases + cards esfriando ───────────────────────────────────── */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className={`${CARD} space-y-4 lg:col-span-5`}>
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-50">
              Progresso por fase
            </h2>
            <Link
              href="/roadmap"
              className="text-xs font-medium text-accent hover:underline"
            >
              Abrir mapa
            </Link>
          </div>

          <div className="space-y-4">
            {data.phase_progress
              .filter((p) => p.total_nodes > 0)
              .map((p) => (
                <div key={p.phase} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-3 text-xs">
                    <span className="truncate text-slate-300">
                      <span className="num text-slate-500">F{p.phase}</span>{" "}
                      {p.title}
                    </span>
                    <span className="num shrink-0 text-slate-500">
                      {p.completion_pct}%
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                    <div
                      className={`h-full rounded-full ${
                        p.phase === 0 ? "bg-emerald-400" : "bg-accent"
                      }`}
                      style={{ width: `${Math.max(2, p.completion_pct)}%` }}
                    />
                  </div>
                </div>
              ))}
          </div>
        </div>

        <div className={`${CARD} space-y-4 lg:col-span-7`}>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Snowflake className="h-4 w-4 text-sky-300" />
              <h2 className="text-base font-semibold text-slate-50">
                Esfriando na memória
              </h2>
            </div>
            <Link
              href="/review"
              className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
            >
              Aquecer <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {data.cooling_cards.length === 0 ? (
            <p className="text-sm text-slate-500">
              Complete etapas de estudo para acompanhar o que está esfriando.
            </p>
          ) : (
            <ul className="divide-y divide-line">
              {data.cooling_cards.slice(0, 6).map((card) => (
                <li
                  key={card.unit_id}
                  className="flex items-center justify-between gap-3 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-100">
                      {card.node_title}
                    </p>
                    <p className="num text-[11px] text-slate-500">
                      {card.unit_type} · S={card.stability}d · D=
                      {card.difficulty}
                    </p>
                  </div>
                  <span
                    className={`num shrink-0 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                      card.retrievability_pct < 88
                        ? "border-sky-400/30 bg-sky-400/10 text-sky-300"
                        : "border-emerald-400/25 bg-emerald-400/10 text-emerald-300"
                    }`}
                  >
                    {card.retrievability_pct}%
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {/* ── Histórico ─────────────────────────────────────────────────── */}
      <section className={`${CARD} space-y-4`}>
        <div className="flex items-center gap-2">
          <History className="h-4 w-4 text-accent" />
          <h2 className="text-base font-semibold text-slate-50">
            Estudos recentes
          </h2>
        </div>

        {data.recent_history.length === 0 ? (
          <p className="text-sm text-slate-500">
            Nenhuma tentativa registrada ainda.
          </p>
        ) : (
          <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {data.recent_history.slice(0, 9).map((item) => (
              <li
                key={item.attempt_id}
                className="space-y-1.5 rounded-xl border border-line bg-canvas/50 p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium text-slate-100">
                    {item.node_title}
                  </span>
                  {item.device_type === "mobile" ? (
                    <Smartphone className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                  ) : (
                    <Laptop className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                  )}
                </div>
                <div className="num flex items-center justify-between text-[11px] text-slate-500">
                  <span>{item.unit_type}</span>
                  <span>
                    {new Date(item.created_at).toLocaleTimeString("pt-BR", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                </div>
                <div className="flex items-center justify-between pt-0.5">
                  <span
                    className={`inline-flex items-center gap-1 text-xs font-medium ${
                      item.is_correct ? "text-emerald-300" : "text-amber-300"
                    }`}
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span className="num">{Math.round(item.score * 100)}%</span>
                  </span>
                  {item.illusion_of_competence && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-400/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                      <AlertTriangle className="h-3 w-3" />
                      Ilusão
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* ── PWA / offline ─────────────────────────────────────────────── */}
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line px-5 py-3.5 text-xs text-slate-500">
        <span className="inline-flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-violet-300" />
          <span data-testid="pwa-sw-status" className="text-slate-300">
            {swRegistered ? "Service Worker Ativo" : "Cache IndexedDB Ativo"}
          </span>
          <span>· modo offline-first</span>
        </span>
        <span className="inline-flex items-center gap-3">
          <span className="num">Outbox: {pendingSyncCount} pendente(s)</span>
          {pendingSyncCount > 0 && (
            <button
              type="button"
              disabled={isSyncing}
              onClick={async () => {
                await syncOfflineGrades();
                void refetch();
              }}
              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
            >
              <CloudUpload className="h-3.5 w-3.5" />
              Sincronizar
            </button>
          )}
        </span>
      </section>
    </div>
  );
}
