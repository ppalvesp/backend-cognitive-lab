"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { Bot, Check, ChevronDown, Lock } from "lucide-react";
import { AuthPromptBanner } from "@/components/auth/AuthPromptBanner";
import { AppShell } from "@/components/layout/AppShell";
import { BlindSummary } from "@/components/study/BlindSummary";
import { ConceptGlossaryRail } from "@/components/study/ConceptGlossaryRail";
import {
  ConceptTutorDrawer,
  type TutorExternalPrompt,
} from "@/components/study/ConceptTutorDrawer";
import {
  formatExplainSelectionPrompt,
  formatQuoteSelectionDraft,
  SelectionTutorPopover,
} from "@/components/study/SelectionTutorPopover";
import { DebugChallenge } from "@/components/study/DebugChallenge";
import { FadedEditor } from "@/components/study/FadedEditor";
import { GlossaryConnectorOverlay } from "@/components/study/GlossaryConnectorOverlay";
import { partitionGlossaryByCodeHalf } from "@/components/study/glossary-utils";
import { PretestGate } from "@/components/study/PretestGate";
import { WorkedExample } from "@/components/study/WorkedExample";
import { fetchNodeStudyCycle, fetchRoadmapGraph } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useReadingComfort } from "@/lib/reading-comfort";
import type {
  ConceptGlossaryItem,
  FoundationLesson,
  NodeStudyCycleResponse,
  RoadmapNodeSummary,
  UnitType,
} from "@/lib/types";

const STAGES: { type: UnitType; short: string; long: string }[] = [
  { type: "pretest", short: "Pré-teste", long: "Pré-teste" },
  { type: "worked_example", short: "Exemplo", long: "Exemplo resolvido" },
  { type: "faded_example", short: "Lacunas", long: "Completar o código" },
  { type: "blind_summary", short: "Resumo", long: "Resumo cego" },
  { type: "debug_challenge", short: "Debug", long: "Desafio de debug" },
];

const TRACKS = [
  { slug: "web-real-life", label: "0.1 Como a web funciona", phase: 0 },
  { slug: "programming-logic-basics", label: "0.2 Lógica sem medo", phase: 0 },
  { slug: "developer-ecosystem", label: "0.3 Ecossistema do dev", phase: 0 },
  { slug: "internet-basics", label: "1.1 Internet e TCP", phase: 1 },
  { slug: "http-https", label: "1.2 HTTP e HTTPS", phase: 1 },
  { slug: "dns-and-hosting", label: "1.3 DNS e hospedagem", phase: 1 },
];

export default function NodeStudyPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ?? "internet-basics";
  const { token } = useAuth();
  const { codeFontScale } = useReadingComfort();

  const [cycle, setCycle] = useState<NodeStudyCycleResponse | null>(null);
  const [roadmapNodes, setRoadmapNodes] = useState<RoadmapNodeSummary[]>([]);
  const [pretestUnlocked, setPretestUnlocked] = useState(false);
  const [activeStageIndex, setActiveStageIndex] = useState(0);
  const [completed, setCompleted] = useState<number[]>([]);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [selectedGlossary, setSelectedGlossary] =
    useState<ConceptGlossaryItem | null>(null);
  const [hoveredTerm, setHoveredTerm] = useState<string | null>(null);
  const [tutorOpen, setTutorOpen] = useState(false);
  const [tutorFocusItem, setTutorFocusItem] =
    useState<ConceptGlossaryItem | null>(null);
  const [tutorInitialDraft, setTutorInitialDraft] = useState<string | null>(
    null
  );
  const [tutorExternalPrompt, setTutorExternalPrompt] =
    useState<TutorExternalPrompt | null>(null);
  const nextPromptIdRef = useRef(1);
  const [showConnectors, setShowConnectors] = useState(true);
  const [layoutVersion, setLayoutVersion] = useState(0);
  const studyLayoutRef = useRef<HTMLDivElement | null>(null);
  const studyRootRef = useRef<HTMLDivElement | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchNodeStudyCycle(slug, token, controller.signal)
      .then((data) => {
        setCycle(data);
        const requestedStage =
          typeof window !== "undefined"
            ? new URLSearchParams(window.location.search).get("stage")
            : null;
        const targetIdx = requestedStage
          ? data.units.findIndex((u) => u.unit_type === requestedStage)
          : -1;
        if (targetIdx > 0) {
          setPretestUnlocked(true);
          setActiveStageIndex(targetIdx);
          setCompleted(data.pretest_completed ? [0] : []);
        } else {
          setPretestUnlocked(data.pretest_completed);
          setCompleted(data.pretest_completed ? [0] : []);
        }
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Erro ao carregar unidades"
        );
      });
    return () => controller.abort();
  }, [slug, token]);

  useEffect(() => {
    const controller = new AbortController();
    fetchRoadmapGraph(token, controller.signal)
      .then((g) => {
        setRoadmapNodes(
          g.nodes.filter((n) => n.available_units_count > 0)
        );
      })
      .catch(() => {
        // fallback to default TRACKS
      });
    return () => controller.abort();
  }, [token]);

  useEffect(() => {
    setLayoutVersion((v) => v + 1);
  }, [codeFontScale]);

  useEffect(() => {
    const handleOpenTutorEvent = () => {
      setTutorInitialDraft(null);
      setTutorOpen(true);
    };
    window.addEventListener("bcl:open-tutor", handleOpenTutorEvent);
    return () =>
      window.removeEventListener("bcl:open-tutor", handleOpenTutorEvent);
  }, []);

  useEffect(() => {
    if (!cycle) return;
    try {
      window.localStorage.setItem(
        "bcl_last_study_v1",
        JSON.stringify({
          slug: cycle.slug,
          title: cycle.title,
          phase: cycle.phase,
          stageIndex: activeStageIndex,
          stageLabel: STAGES[activeStageIndex]?.long ?? "Pré-teste",
          updatedAt: new Date().toISOString(),
        })
      );
    } catch {
      // ignore storage errors
    }
  }, [cycle, activeStageIndex]);

  const markDone = (idx: number) =>
    setCompleted((prev) => (prev.includes(idx) ? prev : [...prev, idx]));

  const goNext = (from: number) => {
    markDone(from);
    setActiveStageIndex(from + 1);
  };

  const activeUnit = cycle?.units[activeStageIndex] ?? null;
  const progressPct = Math.round((completed.length / STAGES.length) * 100);
  const workedUnit = cycle?.units.find(
    (u) => u.unit_type === "worked_example"
  );
  const workedGlossary = useMemo(
    () =>
      (workedUnit?.content_json.concept_glossary as
        | ConceptGlossaryItem[]
        | undefined) ?? [],
    [workedUnit]
  );
  const stageCode =
    activeUnit?.unit_type === "worked_example"
      ? String(activeUnit.content_json.code ?? "")
      : activeUnit?.unit_type === "faded_example"
        ? `${String(activeUnit.content_json.starter_code ?? "")}\n${String(activeUnit.content_json.solution_code ?? "")}`
        : activeUnit?.unit_type === "debug_challenge"
          ? String(activeUnit.content_json.buggy_code ?? "")
          : "";
  const debugFullCode =
    activeUnit?.unit_type === "debug_challenge"
      ? `${String(activeUnit.content_json.buggy_code ?? "")}\n${String(activeUnit.content_json.fixed_code ?? "")}`
      : stageCode;
  const moduleGlossary = useMemo(() => {
    const stageExtras =
      (activeUnit?.content_json.concept_glossary as
        | ConceptGlossaryItem[]
        | undefined) ?? [];

    if (activeUnit?.unit_type === "blind_summary") {
      return workedGlossary;
    }

    const combined: ConceptGlossaryItem[] = [];
    const seen = new Set<string>();
    const codeLower = debugFullCode.toLowerCase();

    for (const item of [...stageExtras, ...workedGlossary]) {
      if (seen.has(item.term)) continue;
      const needle = (item.match ?? item.term).trim().toLowerCase();
      if (needle && codeLower.includes(needle)) {
        seen.add(item.term);
        combined.push(item);
      }
    }
    return combined;
  }, [activeUnit, workedGlossary, debugFullCode]);
  const showSideGlossary =
    pretestUnlocked && activeStageIndex > 0 && moduleGlossary.length > 0;
  const focusedTerm = hoveredTerm ?? selectedGlossary?.term ?? null;
  const supportsCodeConnectors =
    activeUnit?.unit_type === "worked_example" ||
    activeUnit?.unit_type === "debug_challenge";
  const dualRails = useMemo(() => {
    if (
      !supportsCodeConnectors ||
      !stageCode ||
      moduleGlossary.length < 5
    ) {
      return null;
    }
    const split = partitionGlossaryByCodeHalf(stageCode, moduleGlossary);
    if (split.left.length === 0 || split.right.length === 0) {
      return null;
    }
    return split;
  }, [supportsCodeConnectors, stageCode, moduleGlossary]);
  const bumpLayout = () => setLayoutVersion((v) => v + 1);
  const openTutorForItem = (item: ConceptGlossaryItem | null) => {
    setTutorInitialDraft(null);
    setTutorFocusItem(item);
    setTutorOpen(true);
  };
  const openTutorWithDraft = (draft: string) => {
    setTutorFocusItem(null);
    setTutorInitialDraft(draft);
    setTutorOpen(true);
  };
  const sendSelectionToTutor = (snippet: string, autoSend: boolean) => {
    const id = nextPromptIdRef.current++;
    setTutorFocusItem(null);
    setTutorInitialDraft(null);
    setTutorExternalPrompt({
      id,
      text: autoSend
        ? formatExplainSelectionPrompt(snippet)
        : formatQuoteSelectionDraft(snippet),
      autoSend,
    });
    setTutorOpen(true);
  };

  return (
    <AppShell focusMode focusLabel={cycle?.title} focusNodeSlug={slug}>
      <div ref={studyRootRef} className="space-y-6">
        {/* ── Cabeçalho do modo foco ─────────────────────────────────── */}
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <p className="num text-xs text-slate-500">
              {cycle ? `Fase ${cycle.phase} · Modo foco` : "Modo foco"}
            </p>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
              {cycle ? cycle.title : "Carregando módulo..."}
            </h1>
          </div>

          <div className="relative flex shrink-0 items-center gap-2">
            {pretestUnlocked && activeStageIndex > 0 && (
              <button
                type="button"
                data-testid="open-general-tutor-btn"
                onClick={() => openTutorForItem(selectedGlossary)}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-accent/35 bg-accent/10 px-3 text-xs font-medium text-indigo-200 transition-colors hover:border-accent hover:bg-accent/20 hover:text-white"
              >
                <Bot className="h-3.5 w-3.5 text-accent" />
                <span className="hidden sm:inline">Tutor IA (RAG)</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setSwitcherOpen((v) => !v)}
              aria-expanded={switcherOpen}
              data-testid="track-switcher-btn"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line px-3 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
            >
              Trocar trilha
              <ChevronDown className="h-3.5 w-3.5" />
            </button>
            {switcherOpen && (
              <div className="absolute right-0 top-11 z-20 max-h-80 w-72 overflow-y-auto rounded-2xl border border-line-strong bg-overlay p-1.5 shadow-2xl shadow-black/40">
                {(roadmapNodes.length > 0
                  ? roadmapNodes.map((n) => ({
                      slug: n.slug,
                      label: n.title,
                      phase: n.phase,
                    }))
                  : TRACKS
                ).map((track) => (
                  <Link
                    key={track.slug}
                    href={`/study/${track.slug}`}
                    onClick={() => setSwitcherOpen(false)}
                    className={`flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-[13px] transition-colors ${
                      slug === track.slug
                        ? "bg-accent/15 text-indigo-100"
                        : "text-slate-300 hover:bg-white/5"
                    }`}
                  >
                    <span className="truncate">{track.label}</span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        track.phase === 0
                          ? "bg-emerald-400/10 text-emerald-300"
                          : "bg-white/5 text-slate-400"
                      }`}
                    >
                      F{track.phase}
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>

        <AuthPromptBanner contextLabel="seu progresso nas 5 etapas" />

        {error && (
          <div className="rounded-2xl border border-rose-400/25 bg-rose-400/10 p-5 text-sm text-rose-200">
            {error}
          </div>
        )}

        {cycle && cycle.total_units === 0 && (
          <div className="space-y-3 rounded-2xl border border-line bg-surface p-6 text-sm text-slate-300">
            <p>
              Este nó está no mapa curricular e receberá o laboratório completo
              em breve.
            </p>
            <Link
              href="/study/internet-basics"
              className="inline-flex h-10 items-center rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white"
            >
              Estudar internet-basics agora
            </Link>
          </div>
        )}

        {cycle && cycle.total_units > 0 && (
          <>
            {/* ── Stepper com progresso claro ──────────────────────────── */}
            <nav
              aria-label="Etapas do estudo"
              className="space-y-4 rounded-2xl border border-line bg-surface p-4 sm:p-5"
            >
              <ol role="tablist" className="flex items-start">
                {STAGES.map((stage, idx) => {
                  const done = completed.includes(idx);
                  const active = activeStageIndex === idx;
                  const locked = idx > 0 && !pretestUnlocked;
                  return (
                    <li
                      key={stage.type}
                      className={`flex items-start ${
                        idx < STAGES.length - 1 ? "flex-1" : ""
                      }`}
                    >
                      <button
                        type="button"
                        role="tab"
                        aria-selected={active}
                        disabled={locked}
                        data-testid={`step-tab-${stage.type}`}
                        onClick={() => setActiveStageIndex(idx)}
                        className="flex flex-col items-center gap-1.5 disabled:cursor-not-allowed"
                      >
                        <span
                          className={`flex h-9 w-9 items-center justify-center rounded-full border text-xs font-semibold transition-colors ${
                            done
                              ? "border-accent bg-accent text-canvas"
                              : active
                                ? "border-accent bg-accent/10 text-indigo-200 ring-4 ring-accent/15"
                                : locked
                                  ? "border-line text-slate-600"
                                  : "border-line-strong text-slate-300"
                          }`}
                        >
                          {done ? (
                            <Check className="h-4 w-4" strokeWidth={3} />
                          ) : locked ? (
                            <Lock className="h-3.5 w-3.5" />
                          ) : (
                            <span className="num">{idx + 1}</span>
                          )}
                        </span>
                        <span
                          className={`text-[11px] font-medium ${
                            active ? "text-slate-100" : "text-slate-500"
                          } ${active ? "" : "hidden sm:block"}`}
                        >
                          {stage.short}
                        </span>
                      </button>
                      {idx < STAGES.length - 1 && (
                        <span
                          className={`mx-1.5 mt-[18px] h-px flex-1 sm:mx-3 ${
                            done ? "bg-accent/70" : "bg-line-strong"
                          }`}
                        />
                      )}
                    </li>
                  );
                })}
              </ol>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span>
                    Etapa{" "}
                    <span className="num text-slate-300">
                      {activeStageIndex + 1}
                    </span>{" "}
                    de {STAGES.length} · {STAGES[activeStageIndex]?.long}
                  </span>
                  <span className="num">{progressPct}% concluído</span>
                </div>
                <div className="h-1 overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-accent transition-all duration-300"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>
            </nav>

            {activeUnit?.unit_type === "pretest" && (
              <PretestGate
                unit={activeUnit}
                alreadyUnlocked={pretestUnlocked}
                upcomingFoundations={
                  (workedUnit?.content_json.foundations as
                    | FoundationLesson[]
                    | undefined) ?? []
                }
                onUnlocked={() => {
                  setPretestUnlocked(true);
                  markDone(0);
                }}
                onAdvance={() => goNext(0)}
              />
            )}

            {activeUnit && activeUnit.unit_type !== "pretest" && pretestUnlocked && (
              <div
                ref={studyLayoutRef}
                className="relative flex flex-col items-start gap-6 xl:flex-row"
              >
                {showSideGlossary && dualRails && (
                  <ConceptGlossaryRail
                    key={`${activeUnit.unit_type}-left`}
                    side="left"
                    indexedItems={dualRails.left}
                    activeTerm={selectedGlossary?.term ?? null}
                    focusedTerm={focusedTerm}
                    onSelectTerm={setSelectedGlossary}
                    onHoverTerm={setHoveredTerm}
                    onDeepExplain={openTutorForItem}
                    onLayoutChange={bumpLayout}
                    subtitle="Destaques da metade esquerda do código."
                    className="hidden xl:block"
                  />
                )}

                <div className="min-w-0 w-full flex-1">
                  {activeUnit.unit_type === "worked_example" && (
                    <WorkedExample
                      unit={activeUnit}
                      glossaryItems={moduleGlossary}
                      focusedTerm={focusedTerm}
                      highlightMatch={
                        selectedGlossary?.match ?? selectedGlossary?.term ?? null
                      }
                      onSelectTerm={(item) =>
                        setSelectedGlossary((prev) =>
                          prev?.term === item.term ? null : item
                        )
                      }
                      onHoverTerm={setHoveredTerm}
                      onAskFoundation={(item) => {
                        const cleanConcept = item.concept
                          .replace(/^\d+\.\s*/, "")
                          .trim();
                        openTutorWithDraft(
                          `Estou estudando o fundamento "${cleanConcept}" e queria mais um exemplo simples do dia a dia para fixar bem.`
                        );
                      }}
                      onAdvance={() => {
                        setSelectedGlossary(null);
                        setHoveredTerm(null);
                        goNext(1);
                      }}
                    />
                  )}

                  {activeUnit.unit_type === "faded_example" && (
                    <FadedEditor
                      unit={activeUnit}
                      onAdvance={() => {
                        setSelectedGlossary(null);
                        setHoveredTerm(null);
                        goNext(2);
                      }}
                    />
                  )}

                  {activeUnit.unit_type === "blind_summary" && (
                    <BlindSummary
                      unit={activeUnit}
                      nodeSlug={cycle.slug}
                      onDiscussWithTutor={openTutorWithDraft}
                      onAdvance={() => {
                        setSelectedGlossary(null);
                        setHoveredTerm(null);
                        goNext(3);
                      }}
                    />
                  )}

                  {activeUnit.unit_type === "debug_challenge" && (
                    <DebugChallenge
                      unit={activeUnit}
                      glossaryItems={moduleGlossary}
                      focusedTerm={focusedTerm}
                      onSelectTerm={(item) =>
                        setSelectedGlossary((prev) =>
                          prev?.term === item.term ? null : item
                        )
                      }
                      onHoverTerm={setHoveredTerm}
                    />
                  )}
                </div>

                {showSideGlossary && dualRails ? (
                  <>
                    <ConceptGlossaryRail
                      key={`${activeUnit.unit_type}-right`}
                      side="right"
                      indexedItems={dualRails.right}
                      activeTerm={selectedGlossary?.term ?? null}
                      focusedTerm={focusedTerm}
                      onSelectTerm={setSelectedGlossary}
                      onHoverTerm={setHoveredTerm}
                      onDeepExplain={openTutorForItem}
                      showConnectors={showConnectors}
                      onToggleConnectors={() => setShowConnectors((v) => !v)}
                      onLayoutChange={bumpLayout}
                      subtitle="Destaques da metade direita do código."
                      className="hidden xl:block"
                    />
                    <ConceptGlossaryRail
                      key={`${activeUnit.unit_type}-mobile`}
                      side="single"
                      items={moduleGlossary}
                      activeTerm={selectedGlossary?.term ?? null}
                      focusedTerm={focusedTerm}
                      onSelectTerm={setSelectedGlossary}
                      onHoverTerm={setHoveredTerm}
                      onDeepExplain={openTutorForItem}
                      onLayoutChange={bumpLayout}
                      subtitle="Só cobramos o que já ensinamos aqui. Consulte qualquer símbolo novo."
                      className="xl:hidden"
                    />
                  </>
                ) : (
                  showSideGlossary && (
                    <ConceptGlossaryRail
                      key={activeUnit.unit_type}
                      items={moduleGlossary}
                      activeTerm={selectedGlossary?.term ?? null}
                      focusedTerm={focusedTerm}
                      onSelectTerm={
                        supportsCodeConnectors ? setSelectedGlossary : undefined
                      }
                      onHoverTerm={
                        supportsCodeConnectors ? setHoveredTerm : undefined
                      }
                      onDeepExplain={openTutorForItem}
                      showConnectors={showConnectors}
                      onToggleConnectors={
                        supportsCodeConnectors
                          ? () => setShowConnectors((v) => !v)
                          : undefined
                      }
                      onLayoutChange={bumpLayout}
                      defaultCollapsed={activeUnit.unit_type === "blind_summary"}
                      subtitle={
                        activeUnit.unit_type === "blind_summary"
                          ? "Recolhido para preservar o Resumo Cego — abra só se precisar lembrar um símbolo."
                          : "Só cobramos o que já ensinamos aqui. Consulte qualquer símbolo novo."
                      }
                    />
                  )
                )}

                {showSideGlossary && supportsCodeConnectors && (
                  <GlossaryConnectorOverlay
                    containerRef={studyLayoutRef}
                    items={moduleGlossary}
                    focusedTerm={focusedTerm}
                    enabled={showConnectors}
                    layoutVersion={layoutVersion + activeStageIndex}
                  />
                )}
              </div>
            )}
          </>
        )}
        <SelectionTutorPopover
          containerRef={studyRootRef}
          excludeSelector="input, textarea, button, [data-testid='concept-tutor-drawer']"
          testId="selection-ask-tutor-pill"
          onExplainDirectly={(snippet) => sendSelectionToTutor(snippet, true)}
          onQuoteInInput={(snippet) => sendSelectionToTutor(snippet, false)}
        />

        <ConceptTutorDrawer
          open={tutorOpen}
          onOpen={() => openTutorForItem(selectedGlossary)}
          onClose={() => setTutorOpen(false)}
          nodeSlug={slug}
          nodeTitle={cycle?.title}
          unitType={activeUnit?.unit_type ?? "worked_example"}
          focusItem={tutorFocusItem}
          initialDraft={tutorInitialDraft}
          externalPrompt={tutorExternalPrompt}
          onExternalPromptConsumed={() => setTutorExternalPrompt(null)}
        />
      </div>
    </AppShell>
  );
}
