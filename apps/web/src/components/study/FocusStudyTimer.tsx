"use client";

import { useEffect, useState } from "react";
import { CalendarPlus, Check, Pause, Play, RotateCcw, Timer } from "lucide-react";
import { createStudySessionLog } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

type TimerMode = "free" | "25" | "50";

function formatClock(totalSeconds: number): string {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function getLocalIsoDate(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

export function FocusStudyTimer({ nodeSlug }: { nodeSlug?: string }) {
  const { token } = useAuth();
  const [mode, setMode] = useState<TimerMode>("free");
  const [running, setRunning] = useState(false); // Always starts paused until user clicks Play
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  const targetSeconds = mode === "25" ? 25 * 60 : mode === "50" ? 50 * 60 : 0;

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => {
      setElapsedSeconds((prev) => {
        const next = prev + 1;
        if (targetSeconds > 0 && next >= targetSeconds) {
          setRunning(false);
          return targetSeconds;
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [running, targetSeconds]);

  const displaySeconds =
    targetSeconds > 0
      ? Math.max(0, targetSeconds - elapsedSeconds)
      : elapsedSeconds;

  const handleModeSwitch = (nextMode: TimerMode) => {
    setMode(nextMode);
    setRunning(false);
    setElapsedSeconds(0);
    setSavedNotice(null);
  };

  const handleSaveToCalendar = async () => {
    if (elapsedSeconds <= 0 || saving) return;
    setSaving(true);
    setRunning(false);
    try {
      const minutesToSave = Math.max(1, Math.round(elapsedSeconds / 60));
      await createStudySessionLog({
        token: token ?? "local-single-user",
        studyDate: getLocalIsoDate(),
        durationMinutes: minutesToSave,
        source: "timer",
        nodeSlug: nodeSlug || undefined,
        notes: `Sessão cronometrada no Modo Foco (${mode === "free" ? "Livre" : `Pomodoro ${mode}m`})`,
      });
      setSavedNotice(`+${minutesToSave}m salvo`);
      setElapsedSeconds(0);
      window.setTimeout(() => setSavedNotice(null), 3500);
    } catch {
      setSavedNotice("Erro ao salvar");
      window.setTimeout(() => setSavedNotice(null), 3000);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      data-testid="focus-study-timer"
      className="inline-flex h-9 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-xs"
    >
      <Timer
        className={`h-3.5 w-3.5 shrink-0 ${
          running ? "text-emerald-400" : "text-slate-400"
        }`}
      />
      <span
        data-testid="focus-timer-clock"
        className={`num min-w-[44px] text-center font-semibold ${
          running ? "text-emerald-200" : "text-slate-200"
        }`}
      >
        {formatClock(displaySeconds)}
      </span>

      <button
        type="button"
        data-testid="focus-timer-play-btn"
        title={running ? "Pausar cronômetro" : "Iniciar cronômetro de estudo"}
        onClick={() => {
          setSavedNotice(null);
          setRunning((v) => !v);
        }}
        className={`inline-flex h-6 w-6 items-center justify-center rounded-md transition-colors ${
          running
            ? "bg-amber-400/15 text-amber-300 hover:bg-amber-400/25"
            : "bg-accent/15 text-indigo-200 hover:bg-accent/25"
        }`}
      >
        {running ? (
          <Pause className="h-3 w-3" />
        ) : (
          <Play className="h-3 w-3 translate-x-[0.5px]" />
        )}
      </button>

      {elapsedSeconds > 0 && (
        <>
          <button
            type="button"
            data-testid="focus-timer-save-btn"
            disabled={saving}
            title="Registrar tempo estudado no Calendário"
            onClick={() => void handleSaveToCalendar()}
            className="inline-flex h-6 items-center gap-1 rounded-md border border-emerald-400/30 bg-emerald-400/10 px-2 text-[11px] font-medium text-emerald-200 transition-colors hover:bg-emerald-400/20 disabled:opacity-50"
          >
            <CalendarPlus className="h-3 w-3" />
            <span className="hidden sm:inline">
              {saving ? "..." : "Salvar"}
            </span>
          </button>
          <button
            type="button"
            title="Zerar cronômetro"
            onClick={() => {
              setRunning(false);
              setElapsedSeconds(0);
            }}
            className="inline-flex h-6 w-6 items-center justify-center rounded-md text-slate-500 transition-colors hover:bg-white/5 hover:text-slate-200"
          >
            <RotateCcw className="h-3 w-3" />
          </button>
        </>
      )}

      {savedNotice && (
        <span
          data-testid="focus-timer-saved-badge"
          className="inline-flex items-center gap-1 rounded-md bg-emerald-400/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300"
        >
          <Check className="h-2.5 w-2.5" />
          {savedNotice}
        </span>
      )}

      <div className="ml-1 hidden items-center border-l border-line pl-1.5 xl:flex">
        {(["free", "25", "50"] as const).map((opt) => (
          <button
            key={opt}
            type="button"
            onClick={() => handleModeSwitch(opt)}
            className={`rounded px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
              mode === opt
                ? "bg-white/10 text-slate-100"
                : "text-slate-500 hover:text-slate-300"
            }`}
          >
            {opt === "free" ? "Livre" : `${opt}m`}
          </button>
        ))}
      </div>
    </div>
  );
}
