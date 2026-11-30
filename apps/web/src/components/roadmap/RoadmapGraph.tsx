"use client";

import "@xyflow/react/dist/style.css";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Circle,
  Clock,
  GitBranch,
  Hourglass,
  LayoutGrid,
  Lock,
  PlayCircle,
  RefreshCw,
  Sprout,
  type LucideIcon,
} from "lucide-react";
import { fetchRetentionDashboard, fetchRoadmapGraph } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type { RoadmapGraphResponse, RoadmapNodeSummary } from "@/lib/types";

type DisplayStatus =
  | "mastered"
  | "in_progress"
  | "review_pending"
  | "available"
  | "optional"
  | "locked"
  | "soon";

const STATUS_META: Record<
  DisplayStatus,
  { label: string; chip: string; icon: LucideIcon; minimap: string }
> = {
  mastered: {
    label: "Concluído",
    chip: "border-emerald-400/25 bg-emerald-400/10 text-emerald-300",
    icon: CheckCircle2,
    minimap: "#34d399",
  },
  in_progress: {
    label: "Em andamento",
    chip: "border-accent/30 bg-accent/10 text-indigo-200",
    icon: PlayCircle,
    minimap: "#818cf8",
  },
  review_pending: {
    label: "Revisão pendente",
    chip: "border-sky-400/30 bg-sky-400/10 text-sky-300",
    icon: RefreshCw,
    minimap: "#38bdf8",
  },
  available: {
    label: "Disponível",
    chip: "border-line-strong bg-white/5 text-slate-300",
    icon: Circle,
    minimap: "#64748b",
  },
  optional: {
    label: "Aquecimento",
    chip: "border-emerald-400/20 bg-emerald-400/5 text-emerald-300",
    icon: Sprout,
    minimap: "#34d399",
  },
  locked: {
    label: "Bloqueado",
    chip: "border-line text-slate-500",
    icon: Lock,
    minimap: "#334155",
  },
  soon: {
    label: "Em breve",
    chip: "border-line text-slate-500",
    icon: Hourglass,
    minimap: "#334155",
  },
};

const PHASE_BLURB: Record<number, string> = {
  0: "Entenda cliente, servidor e lógica com analogias do dia a dia — sem jargão.",
  1: "Como a internet, o HTTP e o DNS funcionam por baixo de cada aplicativo.",
  2: "Bancos de dados, APIs e segurança: o núcleo que o mercado pede.",
  3: "Testes, cache, containers e deploy para colocar no ar com confiança.",
  4: "Arquitetura distribuída, mensageria e resiliência em escala.",
  5: "LLMs, embeddings, RAG e agentes no dia a dia do backend.",
};

/** Tempo estimado: constante de apresentação por fase (não vem do backend). */
function estimateMinutes(node: RoadmapNodeSummary): number {
  if (node.phase === 0) return 20;
  if (node.phase === 1) return 35;
  return 45;
}

function getDisplayStatus(
  node: RoadmapNodeSummary,
  reviewSlugs: Set<string>
): DisplayStatus {
  if (node.mastery_status === "mastered") return "mastered";
  if (reviewSlugs.has(node.slug)) return "review_pending";
  if (node.mastery_status === "in_progress") return "in_progress";
  if (node.phase === 0 && node.mastery_status === "locked") return "optional";
  if (node.mastery_status === "locked") return "locked";
  if (node.available_units_count === 0) return "soon";
  return node.phase === 0 ? "optional" : "available";
}

function StatusChip({ status }: { status: DisplayStatus }) {
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  return (
    <span
      data-status={status}
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${meta.chip}`}
    >
      <Icon className="h-3 w-3" />
      {meta.label}
    </span>
  );
}

type FlowNodeData = RoadmapNodeSummary &
  Record<string, unknown> & { displayStatus: DisplayStatus };

function RoadmapCustomNode({ data, selected }: NodeProps<Node<FlowNodeData>>) {
  return (
    <div
      className={`w-[240px] rounded-xl border bg-surface px-3.5 py-3 shadow-lg shadow-black/30 transition ${
        selected ? "border-accent ring-2 ring-accent/30" : "border-line-strong"
      } ${data.displayStatus === "locked" || data.displayStatus === "soon" ? "opacity-70" : ""}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-2 !w-2 !border-0 !bg-slate-500"
      />
      <div className="flex items-center justify-between gap-2">
        <span className="num text-[10px] uppercase text-slate-500">
          Fase {data.phase}
        </span>
        <StatusChip status={data.displayStatus} />
      </div>
      <p className="mt-2 text-[13px] font-semibold leading-snug text-slate-100">
        {data.title}
      </p>
      <p className="num mt-2 text-[11px] text-slate-500">
        ≈ {estimateMinutes(data)} min
      </p>
      <Handle
        type="source"
        position={Position.Right}
        className="!h-2 !w-2 !border-0 !bg-accent"
      />
    </div>
  );
}

const NODE_TYPES = { roadmapNode: RoadmapCustomNode };

function NodeCard({
  node,
  status,
}: {
  node: RoadmapNodeSummary;
  status: DisplayStatus;
}) {
  const hasContent = node.available_units_count > 0;
  const dim = status === "locked" || status === "soon";
  const body = (
    <>
      <div className="flex items-center justify-between gap-2">
        <StatusChip status={status} />
        <span className="num inline-flex items-center gap-1 text-[11px] text-slate-500">
          <Clock className="h-3 w-3" />≈ {estimateMinutes(node)} min
        </span>
      </div>
      <h3 className="text-[15px] font-semibold leading-snug text-slate-50">
        {node.title}
      </h3>
      <p className="line-clamp-2 text-[13px] leading-relaxed text-slate-400">
        {node.description}
      </p>
      <div className="mt-auto flex items-center justify-between pt-1 text-xs">
        <span className="text-slate-500">
          {hasContent
            ? `${node.available_units_count} etapas`
            : "Conteúdo em preparação"}
        </span>
        {hasContent && (
          <span className="inline-flex items-center gap-1 font-medium text-accent transition-transform group-hover:translate-x-0.5">
            {status === "review_pending"
              ? "Revisar"
              : status === "in_progress"
                ? "Continuar"
                : "Estudar"}
            <ArrowRight className="h-3.5 w-3.5" />
          </span>
        )}
      </div>
    </>
  );

  const base =
    "group flex min-h-[176px] flex-col gap-3 rounded-2xl border border-line bg-surface p-4 transition-colors";

  return hasContent ? (
    <Link
      href={`/study/${node.slug}`}
      data-testid={`node-card-${node.slug}`}
      className={`${base} hover:border-line-strong hover:bg-[#141c2e] ${
        node.is_recommended_start ? "ring-1 ring-accent/40" : ""
      }`}
    >
      {body}
    </Link>
  ) : (
    <div
      data-testid={`node-card-${node.slug}`}
      className={`${base} ${dim ? "opacity-70" : ""}`}
    >
      {body}
    </div>
  );
}

export function RoadmapGraph() {
  const { token, openOnboarding } = useAuth();
  const [graph, setGraph] = useState<RoadmapGraphResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedPhase, setSelectedPhase] = useState<number | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string>("internet-basics");
  const [viewMode, setViewMode] = useState<"map" | "graph">("map");
  const [reviewSlugs, setReviewSlugs] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("phase") === "0") setSelectedPhase(0);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchRoadmapGraph(token, controller.signal)
      .then((data) => {
        setGraph(data);
        if (data.recommended_start_slug) {
          setSelectedSlug(data.recommended_start_slug);
        }
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Erro ao carregar o Roadmap"
        );
      });
    return () => controller.abort();
  }, [token]);

  // "Revisão pendente" derivada de dados já expostos pelo endpoint de dashboard.
  useEffect(() => {
    if (!token) {
      setReviewSlugs(new Set());
      return;
    }
    const controller = new AbortController();
    fetchRetentionDashboard(token, controller.signal)
      .then((dash) => {
        setReviewSlugs(
          new Set(
            dash.cooling_cards.filter((c) => c.is_overdue).map((c) => c.node_slug)
          )
        );
      })
      .catch(() => {
        // visual only — ignore failures
      });
    return () => controller.abort();
  }, [token]);

  const statusBySlug = useMemo(() => {
    const map = new Map<string, DisplayStatus>();
    graph?.nodes.forEach((n) => map.set(n.slug, getDisplayStatus(n, reviewSlugs)));
    return map;
  }, [graph, reviewSlugs]);

  const filteredNodes = useMemo(() => {
    if (!graph) return [];
    return selectedPhase === null
      ? graph.nodes
      : graph.nodes.filter((n) => n.phase === selectedPhase);
  }, [graph, selectedPhase]);

  const flowNodes: Node<FlowNodeData>[] = useMemo(
    () =>
      filteredNodes.map((node) => ({
        id: node.slug,
        type: "roadmapNode",
        position: { x: node.position_x, y: node.position_y },
        selected: node.slug === selectedSlug,
        data: {
          ...node,
          displayStatus: statusBySlug.get(node.slug) ?? "available",
        },
      })),
    [filteredNodes, selectedSlug, statusBySlug]
  );

  const visibleSlugs = useMemo(
    () => new Set(filteredNodes.map((n) => n.slug)),
    [filteredNodes]
  );

  const flowEdges: Edge[] = useMemo(() => {
    if (!graph) return [];
    return graph.edges
      .filter((e) => visibleSlugs.has(e.source) && visibleSlugs.has(e.target))
      .map((e) => {
        const hot = e.source === selectedSlug || e.target === selectedSlug;
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          animated: hot,
          style: {
            stroke: hot ? "#818cf8" : "rgba(255,255,255,0.18)",
            strokeWidth: 1.6,
          },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: hot ? "#818cf8" : "rgba(255,255,255,0.3)",
          },
        };
      });
  }, [graph, visibleSlugs, selectedSlug]);

  const selectedNode = useMemo(
    () => graph?.nodes.find((n) => n.slug === selectedSlug) ?? null,
    [graph, selectedSlug]
  );

  const stats = useMemo(() => {
    const all = graph?.nodes ?? [];
    const count = (s: DisplayStatus) =>
      all.filter((n) => statusBySlug.get(n.slug) === s).length;
    return {
      done: count("mastered"),
      active: count("in_progress"),
      review: count("review_pending"),
    };
  }, [graph, statusBySlug]);

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-400/25 bg-rose-400/10 p-6 text-sm text-rose-200">
        Falha ao carregar o mapa: {error}
      </div>
    );
  }

  if (!graph) {
    return (
      <div className="space-y-4">
        <div className="h-36 animate-pulse rounded-3xl border border-line bg-surface" />
        <div className="h-72 animate-pulse rounded-3xl border border-line bg-surface" />
      </div>
    );
  }

  const rawRecommendedNode =
    graph.nodes.find((n) => n.slug === graph.recommended_start_slug) ?? null;
  const minPhase = graph.phase_0_unlocked ? 0 : 1;
  const recommendedNode =
    rawRecommendedNode && rawRecommendedNode.mastery_status !== "mastered"
      ? rawRecommendedNode
      : (graph.nodes.find(
          (n) =>
            n.phase >= minPhase &&
            n.available_units_count > 0 &&
            n.mastery_status !== "mastered"
        ) ?? rawRecommendedNode);
  const recommendedSlug =
    recommendedNode?.slug ?? graph.recommended_start_slug;
  const hasCompletedAny = stats.done > 0;
  const phasesToShow = graph.phases.filter(
    (p) =>
      (selectedPhase === null || p.phase === selectedPhase) &&
      p.total_nodes > 0
  );

  return (
    <div className="space-y-8">
      {/* ── Próximo passo ─────────────────────────────────────────────── */}
      {graph.phase_0_unlocked ? (
        <section
          data-testid="phase-zero-unlocked-banner"
          className="flex flex-col gap-5 rounded-3xl border border-emerald-400/20 bg-emerald-400/[0.06] p-5 sm:flex-row sm:items-center sm:justify-between sm:p-7"
        >
          <div className="flex items-start gap-4">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-emerald-400/15 text-emerald-300">
              <Sprout className="h-5 w-5" />
            </span>
            <div className="space-y-1">
              <p className="text-xs font-medium text-emerald-300">
                Modo do Zero ativo · Fase 0 liberada
              </p>
              <h2 className="text-lg font-semibold tracking-tight text-slate-50">
                {hasCompletedAny ? "Continue por" : "Comece por"} &ldquo;
                {recommendedNode?.title ?? "0.1"}&rdquo;
              </h2>
              <p className="text-sm leading-relaxed text-slate-400">
                Um aquecimento leve, com analogias do cotidiano, antes de entrar
                nos protocolos da Fase 1.
              </p>
            </div>
          </div>
          <Link
            href={`/study/${recommendedSlug}`}
            data-testid="phase-zero-start-cta"
            className="relative z-10 inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-5 text-sm font-semibold text-canvas transition-colors hover:bg-emerald-400"
          >
            {hasCompletedAny ? "Próximo módulo" : "Começar agora"}
            <ArrowRight className="h-4 w-4" />
          </Link>
        </section>
      ) : (
        <section className="flex flex-col gap-5 rounded-3xl border border-line bg-surface p-5 sm:flex-row sm:items-center sm:justify-between sm:p-7">
          <div className="space-y-1">
            <p className="text-xs font-medium text-accent">Seu próximo passo</p>
            <h2 className="text-lg font-semibold tracking-tight text-slate-50">
              {recommendedNode?.title ?? "Escolha uma trilha"}
            </h2>
            <p className="text-sm text-slate-400">
              Nunca programou antes? Ative o modo do zero para liberar a Fase 0.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={openOnboarding}
              data-testid="roadmap-open-diagnostic-btn"
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-emerald-400/25 bg-emerald-400/10 px-4 text-sm font-medium text-emerald-200 transition-colors hover:bg-emerald-400/20"
            >
              <Sprout className="h-4 w-4" />
              Começar do zero
            </button>
            {recommendedNode && recommendedNode.available_units_count > 0 && (
              <Link
                href={`/study/${recommendedNode.slug}`}
                data-testid="next-step-cta"
                className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white transition-colors hover:bg-indigo-500"
              >
                Continuar
                <ArrowRight className="h-4 w-4" />
              </Link>
            )}
          </div>
        </section>
      )}

      {/* ── Resumo + controles ────────────────────────────────────────── */}
      <section className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="grid grid-cols-3 gap-2 sm:max-w-md sm:flex-1">
          {[
            { label: "Concluídas", value: stats.done, tone: "text-emerald-300" },
            { label: "Em andamento", value: stats.active, tone: "text-indigo-200" },
            { label: "Revisões", value: stats.review, tone: "text-sky-300" },
          ].map((s) => (
            <div
              key={s.label}
              className="rounded-xl border border-line bg-surface px-3 py-2.5"
            >
              <p className={`num text-xl font-semibold ${s.tone}`}>{s.value}</p>
              <p className="text-[11px] text-slate-500">{s.label}</p>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => setSelectedPhase(null)}
              className={`h-9 rounded-lg px-3 text-xs font-medium transition-colors ${
                selectedPhase === null
                  ? "bg-white/10 text-white"
                  : "text-slate-400 hover:bg-white/5 hover:text-slate-100"
              }`}
            >
              Todas
            </button>
            {graph.phases
              .filter((p) => p.total_nodes > 0)
              .map((p) => (
                <button
                  key={p.phase}
                  type="button"
                  onClick={() => setSelectedPhase(p.phase)}
                  className={`h-9 rounded-lg px-3 text-xs font-medium transition-colors ${
                    selectedPhase === p.phase
                      ? "bg-white/10 text-white"
                      : "text-slate-400 hover:bg-white/5 hover:text-slate-100"
                  }`}
                >
                  Fase {p.phase}
                </button>
              ))}
          </div>

          <div className="inline-flex rounded-xl border border-line p-1">
            <button
              type="button"
              onClick={() => setViewMode("map")}
              data-testid="roadmap-view-list"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium ${
                viewMode === "map"
                  ? "bg-accent/15 text-indigo-200"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              Mapa
            </button>
            <button
              type="button"
              onClick={() => setViewMode("graph")}
              data-testid="roadmap-view-graph"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium ${
                viewMode === "graph"
                  ? "bg-accent/15 text-indigo-200"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              <GitBranch className="h-3.5 w-3.5" />
              Grafo
            </button>
          </div>
        </div>
      </section>

      {/* ── Mapa por fases ────────────────────────────────────────────── */}
      {viewMode === "map" && (
        <div className="space-y-10" data-testid="roadmap-phase-map">
          {phasesToShow.map((phase, idx) => {
            const nodes = graph.nodes.filter((n) => n.phase === phase.phase);
            const done = nodes.filter(
              (n) => statusBySlug.get(n.slug) === "mastered"
            ).length;
            const active = nodes.filter((n) => {
              const s = statusBySlug.get(n.slug);
              return s === "in_progress" || s === "review_pending";
            }).length;
            const pct = Math.round(((done + active * 0.5) / nodes.length) * 100);
            const isZero = phase.phase === 0;
            const next = phasesToShow[idx + 1];

            return (
              <div key={phase.phase} className="space-y-4">
                <section
                  data-testid={`phase-section-${phase.phase}`}
                  className={
                    isZero
                      ? "space-y-5 rounded-3xl border border-emerald-400/15 bg-emerald-400/[0.03] p-5 sm:p-6"
                      : "space-y-5"
                  }
                >
                  <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="num text-xs uppercase text-slate-500">
                          Fase {phase.phase}
                        </span>
                        {isZero && (
                          <span className="rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                            Aquecimento leve
                          </span>
                        )}
                      </div>
                      <h2 className="text-lg font-semibold tracking-tight text-slate-50 sm:text-xl">
                        {phase.title}
                      </h2>
                      <p className="max-w-xl text-sm text-slate-400">
                        {PHASE_BLURB[phase.phase]}
                      </p>
                    </div>
                    <div className="w-full sm:w-56">
                      <div className="mb-1.5 flex items-center justify-between text-[11px] text-slate-500">
                        <span>
                          {done} de {nodes.length} concluídas
                        </span>
                        <span className="num">{pct}%</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                        <div
                          className={`h-full rounded-full ${
                            isZero ? "bg-emerald-400" : "bg-accent"
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  </header>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    {nodes.map((node) => (
                      <NodeCard
                        key={node.slug}
                        node={node}
                        status={statusBySlug.get(node.slug) ?? "available"}
                      />
                    ))}
                  </div>
                </section>

                {isZero && next && (
                  <p className="flex items-center gap-3 text-xs text-slate-500">
                    <span className="h-px flex-1 bg-line" />
                    Quando estiver confortável, siga para a Fase {next.phase}
                    <span className="h-px flex-1 bg-line" />
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* ── Grafo de dependências ─────────────────────────────────────── */}
      {viewMode === "graph" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <div
              data-testid="react-flow-wrapper"
              className="h-[520px] w-full overflow-hidden rounded-2xl border border-line bg-canvas sm:h-[620px]"
            >
              <ReactFlow
                nodes={flowNodes}
                edges={flowEdges}
                nodeTypes={NODE_TYPES}
                onNodeClick={(_, node) => setSelectedSlug(node.id)}
                fitView
                fitViewOptions={{ padding: 0.18 }}
                minZoom={0.25}
                maxZoom={1.5}
                proOptions={{ hideAttribution: true }}
              >
                <Background color="rgba(255,255,255,0.06)" gap={24} />
                <Controls showInteractive={false} />
                <MiniMap
                  pannable
                  zoomable
                  className="!hidden sm:!block"
                  maskColor="rgba(11,15,23,0.7)"
                  nodeColor={(n) => {
                    const s = (n.data as FlowNodeData | undefined)
                      ?.displayStatus;
                    return s ? STATUS_META[s].minimap : "#334155";
                  }}
                />
              </ReactFlow>
            </div>
          </div>

          <aside className="lg:col-span-4">
            {selectedNode && (
              <div className="sticky top-24 space-y-4 rounded-2xl border border-line bg-surface p-5">
                <div className="flex items-center justify-between gap-2">
                  <StatusChip
                    status={statusBySlug.get(selectedNode.slug) ?? "available"}
                  />
                  <span className="num text-[11px] text-slate-500">
                    {selectedNode.slug}
                  </span>
                </div>
                <div>
                  <h2 className="text-lg font-semibold tracking-tight text-slate-50">
                    {selectedNode.title}
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed text-slate-400">
                    {selectedNode.description}
                  </p>
                </div>

                <div className="space-y-2 rounded-xl border border-line bg-canvas/60 p-3.5">
                  <p className="text-xs font-medium text-slate-300">
                    Pré-requisitos
                  </p>
                  {selectedNode.prerequisites.length === 0 ? (
                    <p className="flex items-center gap-1.5 text-xs text-emerald-300">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Nenhum — pode começar por aqui
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {selectedNode.prerequisites.map((pre) => (
                        <button
                          key={pre}
                          type="button"
                          onClick={() => setSelectedSlug(pre)}
                          className="num rounded-md border border-line px-2 py-1 text-[11px] text-indigo-200 transition-colors hover:border-accent/40"
                        >
                          {pre}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {selectedNode.available_units_count > 0 ? (
                  <Link
                    href={`/study/${selectedNode.slug}`}
                    data-testid="start-node-study-link"
                    className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-accent-strong text-sm font-semibold text-white transition-colors hover:bg-indigo-500"
                  >
                    <BookOpen className="h-4 w-4" />
                    Iniciar ciclo de 5 etapas
                  </Link>
                ) : (
                  <p className="rounded-xl border border-line p-3.5 text-xs leading-relaxed text-slate-400">
                    O conteúdo desta trilha está em preparação. Enquanto isso,
                    explore as trilhas com laboratório completo.
                  </p>
                )}
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
