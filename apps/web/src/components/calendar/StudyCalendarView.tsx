"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Flame,
  Plus,
  Sparkles,
  Target,
  Trash2,
  Trophy,
} from "lucide-react";
import {
  createStudySessionLog,
  deleteStudySessionLog,
  fetchStudyCalendar,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  CalendarDaySummary,
  StudyCalendarResponse,
  StudyGoalRecommendation,
} from "@/lib/types";

const WEEKDAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

const MONTH_NAMES = [
  "Janeiro",
  "Fevereiro",
  "Março",
  "Abril",
  "Maio",
  "Junho",
  "Julho",
  "Agosto",
  "Setembro",
  "Outubro",
  "Novembro",
  "Dezembro",
];

const QUICK_PRESETS = [
  { label: "+15m", minutes: 15 },
  { label: "+30m", minutes: 30 },
  { label: "+45m", minutes: 45 },
  { label: "+1h", minutes: 60 },
  { label: "+1h30", minutes: 90 },
  { label: "+2h", minutes: 120 },
];

const TOPIC_OPTIONS = [
  { value: "", label: "Estudo geral / Revisão" },
  { value: "web-real-life", label: "0.1 Como a Web Funciona" },
  { value: "programming-logic-basics", label: "0.2 Lógica sem Medo" },
  { value: "developer-ecosystem", label: "0.3 Ecossistema do Dev" },
  { value: "internet-basics", label: "1.1 Internet e TCP" },
  { value: "http-https", label: "1.2 HTTP e HTTPS" },
  { value: "dns-and-hosting", label: "1.3 DNS e Hospedagem" },
];

function formatCompactDuration(minutes: number): string {
  if (minutes <= 0) return "";
  if (minutes < 60) return `${minutes}m`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `${h}h` : `${h}h${String(m).padStart(2, "0")}`;
}

function formatHours(hours: number): string {
  return `${hours.toLocaleString("pt-BR", {
    minimumFractionDigits: hours % 1 === 0 ? 0 : 1,
    maximumFractionDigits: 1,
  })}h`;
}

function formatHumanDate(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return isoDate;
  return `${String(d).padStart(2, "0")} de ${MONTH_NAMES[m - 1]} de ${y}`;
}

function intensityCellStyle(intensity: number): string {
  switch (intensity) {
    case 1:
      return "border-emerald-500/25 bg-emerald-500/[0.08] text-emerald-100";
    case 2:
      return "border-emerald-500/40 bg-emerald-500/[0.15] text-emerald-50";
    case 3:
      return "border-emerald-400/55 bg-emerald-500/[0.22] text-white";
    case 4:
      return "border-emerald-400/80 bg-emerald-500/[0.30] text-white shadow-sm shadow-emerald-500/15";
    default:
      return "border-line bg-canvas/55 text-slate-400 hover:border-line-strong hover:text-slate-200";
  }
}

function GoalCard({ goal }: { goal: StudyGoalRecommendation }) {
  const barWidth = Math.min(100, goal.progress_pct);
  const reached = goal.progress_pct >= 100;

  return (
    <div
      data-testid={`goal-card-${goal.horizon}`}
      className="flex flex-col justify-between rounded-2xl border border-line bg-surface p-5"
    >
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {goal.label}
          </span>
          <span
            className={`num rounded-full px-2 py-0.5 text-[11px] font-medium ${
              reached
                ? "bg-emerald-400/15 text-emerald-300"
                : "bg-accent/15 text-indigo-200"
            }`}
          >
            {Math.round(goal.progress_pct)}%
          </span>
        </div>

        <div className="flex items-baseline gap-1.5">
          <span className="num text-2xl font-semibold tracking-tight text-slate-50">
            {formatHours(goal.actual_hours)}
          </span>
          <span className="num text-sm text-slate-500">
            / {formatHours(goal.recommended_hours)} recomendadas
          </span>
        </div>

        <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.08]">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              reached ? "bg-emerald-400" : "bg-accent"
            }`}
            style={{ width: `${barWidth}%` }}
          />
        </div>
      </div>

      <p className="mt-3 text-xs leading-relaxed text-slate-400">
        {goal.rationale}
      </p>
    </div>
  );
}

export function StudyCalendarView() {
  const { token, quickStartSession, openOnboarding } = useAuth();
  const now = useMemo(() => new Date(), []);
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [data, setData] = useState<StudyCalendarResponse | null>(null);
  const [selectedDate, setSelectedDate] = useState<string>(
    `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`
  );
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Quick-log form state
  const [durationMinutes, setDurationMinutes] = useState<number>(45);
  const [nodeSlug, setNodeSlug] = useState<string>("");
  const [notes, setNotes] = useState<string>("");

  const loadCalendar = useCallback(
    async (activeToken: string, y: number, m: number, signal?: AbortSignal) => {
      setLoading(true);
      try {
        const res = await fetchStudyCalendar({
          token: activeToken,
          year: y,
          month: m,
          signal,
        });
        setData(res);
        setError(null);
      } catch (err: unknown) {
        if (signal?.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Erro ao carregar calendário de estudos"
        );
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void loadCalendar(token, year, month, controller.signal);
    return () => controller.abort();
  }, [token, year, month, loadCalendar]);

  const leadingEmptyCells = useMemo(() => {
    return new Date(year, month - 1, 1).getDay();
  }, [year, month]);

  const selectedDay: CalendarDaySummary | null = useMemo(() => {
    if (!data) return null;
    return (
      data.days.find((d) => d.date === selectedDate) ??
      data.days.find((d) => d.date === data.today) ??
      data.days[0] ??
      null
    );
  }, [data, selectedDate]);

  const goPrevMonth = () => {
    if (month === 1) {
      setYear((y) => y - 1);
      setMonth(12);
    } else {
      setMonth((m) => m - 1);
    }
  };

  const goNextMonth = () => {
    if (month === 12) {
      setYear((y) => y + 1);
      setMonth(1);
    } else {
      setMonth((m) => m + 1);
    }
  };

  const goToday = () => {
    const todayNow = new Date();
    const y = todayNow.getFullYear();
    const m = todayNow.getMonth() + 1;
    const d = todayNow.getDate();
    setYear(y);
    setMonth(m);
    setSelectedDate(
      `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`
    );
  };

  const handleLogSession = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDay || durationMinutes < 1) return;
    setSaving(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      await createStudySessionLog({
        token: activeToken,
        studyDate: selectedDay.date,
        durationMinutes,
        nodeSlug: nodeSlug || undefined,
        notes: notes || undefined,
      });
      setNotes("");
      await loadCalendar(activeToken, year, month);
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Erro ao registrar sessão"
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteEntry = async (sessionId: string) => {
    if (!token) return;
    setSaving(true);
    try {
      await deleteStudySessionLog({ token, sessionId });
      await loadCalendar(token, year, month);
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Erro ao remover registro"
      );
    } finally {
      setSaving(false);
    }
  };

  if (!token) {
    return (
      <div className="rounded-2xl border border-line bg-surface p-8 text-center space-y-4">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-accent/15 text-accent">
          <CalendarDays className="h-6 w-6" />
        </div>
        <div className="space-y-1.5">
          <h2 className="text-lg font-semibold text-slate-50">
            Ative sua sessão para acompanhar seu calendário de estudos
          </h2>
          <p className="mx-auto max-w-md text-sm text-slate-400">
            Registre suas horas diárias, acompanhe sua sequência de dias
            estudados e veja suas metas recomendadas (diária, semanal, mensal e
            anual).
          </p>
        </div>
        <button
          type="button"
          data-testid="calendar-quickstart-btn"
          onClick={() => void quickStartSession()}
          className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white transition-colors hover:bg-indigo-500"
        >
          Iniciar Sessão Agora
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6" data-testid="study-calendar-view">
      {error && (
        <div className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      {/* ── Recomendações: Diária, Semanal, Mensal e Anual ─────────────────── */}
      {data && (
        <section className="space-y-3" aria-label="Metas recomendadas de estudo">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Target className="h-4 w-4 text-accent" />
              <h2 className="text-sm font-semibold text-slate-100">
                Recomendações para o seu perfil:{" "}
                <span className="text-indigo-200">
                  {data.recommendations.profile_label}
                </span>
              </h2>
            </div>
            <button
              type="button"
              onClick={openOnboarding}
              className="text-xs font-medium text-slate-400 transition-colors hover:text-indigo-200"
            >
              Alterar nível de experiência →
            </button>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <GoalCard goal={data.recommendations.daily} />
            <GoalCard goal={data.recommendations.weekly} />
            <GoalCard goal={data.recommendations.monthly} />
            <GoalCard goal={data.recommendations.yearly} />
          </div>

          <div className="flex items-start gap-3 rounded-xl border border-accent/20 bg-accent/[0.06] px-4 py-3 text-xs leading-relaxed text-indigo-100">
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
            <span>{data.recommendations.cognitive_tip}</span>
          </div>
        </section>
      )}

      {/* ── Indicadores de consistência (Streak + Dias Estudados) ──────────── */}
      {data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-line bg-surface p-4">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
              <Flame className="h-3.5 w-3.5 text-amber-400" />
              Sequência atual
            </p>
            <p
              data-testid="calendar-streak-days"
              className="num mt-1 text-xl font-semibold text-slate-50"
            >
              {data.summary.streak_days}{" "}
              <span className="text-xs font-normal text-slate-400">
                {data.summary.streak_days === 1 ? "dia" : "dias"}
              </span>
            </p>
          </div>

          <div className="rounded-xl border border-line bg-surface p-4">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
              <Trophy className="h-3.5 w-3.5 text-emerald-400" />
              Melhor sequência
            </p>
            <p className="num mt-1 text-xl font-semibold text-slate-50">
              {data.summary.best_streak_days}{" "}
              <span className="text-xs font-normal text-slate-400">
                {data.summary.best_streak_days === 1 ? "dia" : "dias"}
              </span>
            </p>
          </div>

          <div className="rounded-xl border border-line bg-surface p-4">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
              <CalendarDays className="h-3.5 w-3.5 text-accent" />
              Dias no mês
            </p>
            <p className="num mt-1 text-xl font-semibold text-slate-50">
              {data.summary.days_studied_month}
            </p>
          </div>

          <div className="rounded-xl border border-line bg-surface p-4">
            <p className="flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
              <Clock className="h-3.5 w-3.5 text-sky-400" />
              Dias no ano
            </p>
            <p className="num mt-1 text-xl font-semibold text-slate-50">
              {data.summary.days_studied_year}
            </p>
          </div>
        </div>
      )}

      {/* ── Grade Mensal + Painel Lateral do Dia Selecionado ───────────────── */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Calendário Mensal */}
        <section className="rounded-2xl border border-line bg-surface p-4 sm:p-6 xl:col-span-8">
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-slate-50">
                {MONTH_NAMES[month - 1]} {year}
              </h2>
              <p className="text-xs text-slate-400">
                Clique em qualquer dia para ver detalhes ou registrar tempo de
                estudo.
              </p>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={goToday}
                className="h-9 rounded-lg border border-line px-3 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
              >
                Hoje
              </button>
              <button
                type="button"
                aria-label="Mês anterior"
                onClick={goPrevMonth}
                className="flex h-9 w-9 items-center justify-center rounded-lg border border-line text-slate-300 transition-colors hover:border-line-strong hover:text-white"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                aria-label="Próximo mês"
                onClick={goNextMonth}
                className="flex h-9 w-9 items-center justify-center rounded-lg border border-line text-slate-300 transition-colors hover:border-line-strong hover:text-white"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="mb-2 grid grid-cols-7 gap-1.5 text-center text-[11px] font-medium uppercase tracking-wider text-slate-500">
            {WEEKDAYS.map((wd) => (
              <div key={wd} className="py-1">
                {wd}
              </div>
            ))}
          </div>

          <div
            data-testid="calendar-month-grid"
            className="grid grid-cols-7 gap-1.5 sm:gap-2"
          >
            {Array.from({ length: leadingEmptyCells }).map((_, idx) => (
              <div key={`empty-${idx}`} className="aspect-square sm:aspect-[4/3]" />
            ))}

            {(data?.days ?? []).map((day) => {
              const dayNum = Number(day.date.split("-")[2]);
              const isToday = day.date === data?.today;
              const isSelected = selectedDay?.date === day.date;
              const compactTime = formatCompactDuration(day.total_minutes);

              return (
                <button
                  key={day.date}
                  type="button"
                  data-testid={`calendar-day-${day.date}`}
                  onClick={() => setSelectedDate(day.date)}
                  className={`relative flex aspect-square flex-col items-start justify-between rounded-xl border p-1.5 text-left transition-all sm:aspect-[4/3] sm:p-2.5 ${intensityCellStyle(
                    day.intensity
                  )} ${
                    isSelected
                      ? "ring-2 ring-accent ring-offset-2 ring-offset-surface"
                      : ""
                  }`}
                >
                  <div className="flex w-full items-center justify-between">
                    <span
                      className={`num text-xs font-semibold sm:text-sm ${
                        isToday ? "text-indigo-300" : ""
                      }`}
                    >
                      {dayNum}
                    </span>
                    {isToday && (
                      <span
                        title="Hoje"
                        className="h-1.5 w-1.5 rounded-full bg-accent"
                      />
                    )}
                  </div>

                  {compactTime ? (
                    <span className="num rounded-md bg-black/25 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-200 sm:text-[11px]">
                      {compactTime}
                    </span>
                  ) : (
                    <span className="text-[10px] text-slate-600">—</span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Legenda de intensidade */}
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 text-[11px] text-slate-400">
            <span>{loading ? "Atualizando..." : "Intensidade vs. meta diária"}</span>
            <div className="flex items-center gap-1.5">
              <span>0h</span>
              {[0, 1, 2, 3, 4].map((lvl) => (
                <span
                  key={lvl}
                  className={`h-3.5 w-3.5 rounded border ${intensityCellStyle(lvl)}`}
                />
              ))}
              <span>Meta 100%+</span>
            </div>
          </div>
        </section>

        {/* Painel de Detalhes + Registrar Sessão */}
        <aside className="space-y-4 rounded-2xl border border-line bg-surface p-5 xl:col-span-4">
          {selectedDay && (
            <>
              <div className="space-y-1 border-b border-line pb-4">
                <p className="text-[11px] font-medium uppercase tracking-wider text-accent">
                  Detalhes do dia
                </p>
                <h3 className="text-base font-semibold text-slate-50">
                  {formatHumanDate(selectedDay.date)}
                </h3>
                <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-slate-300">
                  <span
                    data-testid="selected-day-total"
                    className="num inline-flex items-center gap-1 rounded-md bg-emerald-400/10 px-2 py-0.5 font-semibold text-emerald-300"
                  >
                    <Clock className="h-3.5 w-3.5" />
                    {selectedDay.total_minutes > 0
                      ? `${formatCompactDuration(selectedDay.total_minutes)} (${formatHours(selectedDay.total_hours)})`
                      : "0 min"}
                  </span>
                  <span className="num text-slate-400">
                    {selectedDay.attempts_count} atividades
                  </span>
                </div>
              </div>

              {/* Formulário de Registro de Tempo */}
              <form
                onSubmit={handleLogSession}
                data-testid="log-study-session-form"
                className="space-y-3"
              >
                <p className="text-xs font-semibold text-slate-200">
                  Registrar tempo estudado neste dia
                </p>

                <div className="flex flex-wrap gap-1.5">
                  {QUICK_PRESETS.map((preset) => (
                    <button
                      key={preset.minutes}
                      type="button"
                      data-testid={`preset-min-${preset.minutes}`}
                      onClick={() => setDurationMinutes(preset.minutes)}
                      className={`num rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                        durationMinutes === preset.minutes
                          ? "border-accent bg-accent/15 text-indigo-100"
                          : "border-line bg-canvas text-slate-400 hover:border-line-strong hover:text-slate-200"
                      }`}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-1">
                  <label className="space-y-1 text-xs text-slate-400">
                    <span>Duração (minutos)</span>
                    <input
                      type="number"
                      min={1}
                      max={720}
                      required
                      data-testid="session-minutes-input"
                      value={durationMinutes}
                      onChange={(e) =>
                        setDurationMinutes(Math.max(1, Number(e.target.value)))
                      }
                      className="num h-10 w-full rounded-xl border border-line bg-canvas px-3 text-sm text-slate-100 focus:border-accent focus:outline-none"
                    />
                  </label>

                  <label className="space-y-1 text-xs text-slate-400">
                    <span>Tópico estudado (opcional)</span>
                    <select
                      value={nodeSlug}
                      onChange={(e) => setNodeSlug(e.target.value)}
                      className="h-10 w-full rounded-xl border border-line bg-canvas px-3 text-sm text-slate-100 focus:border-accent focus:outline-none"
                    >
                      {TOPIC_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <label className="block space-y-1 text-xs text-slate-400">
                  <span>Nota rápida (opcional)</span>
                  <input
                    type="text"
                    maxLength={280}
                    placeholder="Ex.: Reviseis funções e dicionários em Python"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="h-10 w-full rounded-xl border border-line bg-canvas px-3 text-sm text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
                  />
                </label>

                <button
                  type="submit"
                  disabled={saving}
                  data-testid="save-study-session-btn"
                  className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-60"
                >
                  <Plus className="h-4 w-4" />
                  {saving ? "Salvando..." : "Registrar tempo de estudo"}
                </button>
              </form>

              {/* Sessões e tópicos registrados no dia */}
              <div className="space-y-2.5 border-t border-line pt-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Registros deste dia
                </p>

                {selectedDay.entries.length === 0 &&
                selectedDay.attempts_count === 0 ? (
                  <p className="text-xs text-slate-500">
                    Nenhum estudo registrado nesta data ainda.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selectedDay.entries.map((entry) => (
                      <div
                        key={entry.id}
                        className="flex items-start justify-between gap-2 rounded-xl border border-line bg-canvas/70 p-3 text-xs"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <p className="num font-semibold text-emerald-300">
                            {formatCompactDuration(entry.duration_minutes)}
                            {entry.node_slug && (
                              <span className="ml-2 font-sans font-normal text-slate-300">
                                · {entry.node_slug}
                              </span>
                            )}
                          </p>
                          {entry.notes && (
                            <p className="text-slate-400">{entry.notes}</p>
                          )}
                        </div>
                        <button
                          type="button"
                          aria-label="Remover registro"
                          onClick={() => void handleDeleteEntry(entry.id)}
                          className="rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-rose-500/10 hover:text-rose-300"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}

                    {selectedDay.attempts_count > 0 && (
                      <div className="flex items-center gap-2 rounded-xl border border-line bg-canvas/50 p-3 text-xs text-slate-300">
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-accent" />
                        <span>
                          {selectedDay.attempts_count} exercícios/revisões
                          concluídos na plataforma
                          {selectedDay.topics.length > 0
                            ? ` (${selectedDay.topics.slice(0, 2).join(", ")})`
                            : ""}
                          .
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
