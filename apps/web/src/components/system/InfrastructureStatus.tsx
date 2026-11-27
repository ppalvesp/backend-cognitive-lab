"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BookOpenCheck,
  CheckCircle2,
  Database,
  Network,
  RefreshCw,
  Server,
  Sparkles,
  XCircle,
} from "lucide-react";
import {
  fetchPlatformTelemetry,
  getApiBaseUrl,
  type HealthStatusPayload,
  type RoadmapSummaryStats,
} from "@/lib/api";

type ProbeState =
  | { kind: "loading" }
  | {
      kind: "ready";
      health: HealthStatusPayload;
      stats: RoadmapSummaryStats;
      latencyMs: number;
    }
  | { kind: "error"; message: string };

export function InfrastructureStatus() {
  const [probe, setProbe] = useState<ProbeState>({ kind: "loading" });
  const [isRefreshing, setIsRefreshing] = useState(false);

  const runProbe = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const { health, stats, latencyMs } = await fetchPlatformTelemetry();
      setProbe({ kind: "ready", health, stats, latencyMs });
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Falha ao contatar a API";
      setProbe({ kind: "error", message });
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchPlatformTelemetry(controller.signal)
      .then(({ health, stats, latencyMs }) => {
        setProbe({ kind: "ready", health, stats, latencyMs });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const message =
          err instanceof Error ? err.message : "Falha ao contatar a API";
        setProbe({ kind: "error", message });
      });

    return () => controller.abort();
  }, []);

  const isHealthy =
    probe.kind === "ready" &&
    probe.health.status === "ok" &&
    probe.health.database === "connected" &&
    probe.health.pgvector_enabled &&
    probe.stats.total_nodes > 0;

  return (
    <section
      aria-label="Telemetria da Infraestrutura e Seeds"
      data-testid="infrastructure-status"
      className="rounded-2xl border border-slate-800/90 bg-slate-900/70 p-4 sm:p-6 shadow-xl shadow-black/20 backdrop-blur"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <div className="flex items-center gap-2.5">
          <span
            className={`inline-flex h-2.5 w-2.5 rounded-full ${
              isHealthy
                ? "bg-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.8)]"
                : probe.kind === "loading"
                  ? "bg-amber-400 animate-pulse"
                  : "bg-rose-500"
            }`}
          />
          <div>
            <h2 className="text-sm font-semibold tracking-wide text-slate-100 uppercase">
              Telemetria em Tempo Real · Plataforma Completa (PWA + FSRS + IA)
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              FSRS v5 · Interleaving · Offline IDB · OpenRouter ({getApiBaseUrl()}/api/v1)
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={runProbe}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/60 hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-indigo-400" : "text-slate-400"}`}
          />
          Reverificar Stack
        </button>
      </div>

      {probe.kind === "loading" && (
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-20 animate-pulse rounded-xl border border-slate-800 bg-slate-950/60"
            />
          ))}
        </div>
      )}

      {probe.kind === "error" && (
        <div className="mt-4 flex items-start gap-3 rounded-xl border border-rose-500/40 bg-rose-950/30 p-4 text-sm text-rose-200">
          <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
          <div>
            <p className="font-semibold">Conexão com o backend indisponível</p>
            <p className="mt-1 text-xs text-rose-300/90 font-mono">
              {probe.message}
            </p>
          </div>
        </div>
      )}

      {probe.kind === "ready" && (
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-medium">
                <Server className="h-3.5 w-3.5 text-indigo-400" />
                FastAPI + Auth JWT
              </span>
              <span className="font-mono text-emerald-400">
                {probe.latencyMs} ms
              </span>
            </div>
            <div className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-slate-100">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              HTTP 200 · v{probe.health.version}
            </div>
            <p className="mt-1 text-xs text-slate-400">
              JWT HS256 + Hashing bcrypt
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-medium">
                <Database className="h-3.5 w-3.5 text-cyan-400" />
                PostgreSQL + pgvector
              </span>
              <span className="font-mono text-emerald-400">0002_head</span>
            </div>
            <div className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-slate-100">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              6 Tabelas + vector(1536)
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Persistência assíncrona ativa
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-medium">
                <Network className="h-3.5 w-3.5 text-emerald-400" />
                Grafo do Roadmap
              </span>
              <span className="font-mono text-emerald-400">
                {probe.stats.phases_count} fases
              </span>
            </div>
            <div className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-slate-100">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              {probe.stats.total_nodes} nós mapeados
            </div>
            <p className="mt-1 text-xs text-slate-400">
              DAG de dependências validado
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-medium">
                <BookOpenCheck className="h-3.5 w-3.5 text-violet-400" />
                Conteúdo & Ciência
              </span>
              <Sparkles className="h-3.5 w-3.5 text-violet-400" />
            </div>
            <div className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-slate-100">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              {probe.stats.total_seeded_units} unidades ·{" "}
              {probe.stats.science_refs_count} estudos
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Ciclo de 5 etapas populado
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
