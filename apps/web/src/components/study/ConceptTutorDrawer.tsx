"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpenCheck,
  Bot,
  Cpu,
  ExternalLink,
  Maximize2,
  Minimize2,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { askConceptTutorStream, fetchTutorStatus } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  formatExplainSelectionPrompt,
  formatQuoteSelectionDraft,
  SelectionTutorPopover,
} from "./SelectionTutorPopover";
import type {
  ConceptGlossaryItem,
  TutorChatTurn,
  TutorCitationRead,
  TutorProvider,
  TutorRuntimeStatusResponse,
} from "@/lib/types";

interface RichChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  provider?: TutorProvider;
  modelUsed?: string;
  citations?: TutorCitationRead[];
  mcpToolsUsed?: string[];
  socraticMode?: boolean;
  isStreaming?: boolean;
}

function renderFormattedMarkdown(text: string): React.ReactNode[] {
  const segments = text.split(/(```[\s\S]*?```)/g);
  return segments.map((seg, idx) => {
    if (seg.startsWith("```") && seg.endsWith("```")) {
      const lines = seg.slice(3, -3).split("\n");
      const firstLine = lines[0]?.trim() ?? "";
      const codeBody =
        /^[a-zA-Z0-9_-]+$/.test(firstLine) && lines.length > 1
          ? lines.slice(1).join("\n")
          : lines.join("\n");
      return (
        <pre
          key={idx}
          className="my-2.5 overflow-x-auto rounded-xl border border-line-strong bg-canvas p-3 font-mono text-xs leading-6 text-slate-100"
        >
          <code>{codeBody.trim()}</code>
        </pre>
      );
    }

    return (
      <div key={idx} className="space-y-2 whitespace-pre-wrap">
        {seg
          .trim()
          .split(/\n{2,}/)
          .filter(Boolean)
          .map((para, pIdx) => {
            if (para.startsWith("### ")) {
              return (
                <h4
                  key={pIdx}
                  className="text-xs font-semibold tracking-wide text-indigo-200"
                >
                  {renderInlineTokens(para.slice(4))}
                </h4>
              );
            }
            return (
              <p key={pIdx} className="leading-relaxed">
                {renderInlineTokens(para)}
              </p>
            );
          })}
      </div>
    );
  });
}

function renderInlineTokens(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-slate-50">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className="rounded bg-white/[0.08] px-1.5 py-0.5 font-mono text-[0.9em] text-indigo-200"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

function providerLabel(provider?: TutorProvider, model?: string): string {
  if (provider === "ollama_local") {
    return `Ollama Local · ${model ?? "Qwen3 8B"}`;
  }
  if (provider === "openrouter_rag") {
    return `RAG pgvector + IA (${model ?? "Cloud"})`;
  }
  return "RAG Oficial pgvector (Offline)";
}

export interface TutorExternalPrompt {
  id: number;
  text: string;
  autoSend: boolean;
}

export function ConceptTutorDrawer({
  open,
  onOpen,
  onClose,
  nodeSlug,
  nodeTitle,
  unitType,
  focusItem,
  initialDraft,
  externalPrompt,
  onExternalPromptConsumed,
}: {
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  nodeSlug: string;
  nodeTitle?: string;
  unitType: string;
  focusItem: ConceptGlossaryItem | null;
  initialDraft?: string | null;
  externalPrompt?: TutorExternalPrompt | null;
  onExternalPromptConsumed?: () => void;
}) {
  const { token } = useAuth();
  const [status, setStatus] = useState<TutorRuntimeStatusResponse | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [messagesByScope, setMessagesByScope] = useState<
    Record<string, RichChatMessage[]>
  >({});
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const conversationRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const lastConsumedPromptIdRef = useRef<number | null>(null);

  const focusTerm = focusItem?.term ?? null;
  const scopeKey = `${nodeSlug}::${focusTerm ?? "__general__"}`;
  const messages = useMemo(
    () => messagesByScope[scopeKey] ?? [],
    [messagesByScope, scopeKey]
  );

  const setScopedMessages = (
    updater: (prev: RichChatMessage[]) => RichChatMessage[]
  ) => {
    setMessagesByScope((all) => ({
      ...all,
      [scopeKey]: updater(all[scopeKey] ?? []),
    }));
  };

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    fetchTutorStatus(controller.signal)
      .then(setStatus)
      .catch(() => {
        // non-blocking status check
      });
    return () => controller.abort();
  }, [open]);

  // Update default suggestions when switching scope (preserving existing chat messages!)
  useEffect(() => {
    const label = focusItem?.term ?? "esta etapa";
    setError(null);
    setSuggestions([
      `Me explique \`${label}\` do zero com outra analogia do dia a dia.`,
      `Mostre um exemplo mínimo de 3 linhas usando \`${label}\`.`,
      `O que acontece na prática se eu tirar ou errar \`${label}\`?`,
    ]);
  }, [scopeKey, focusItem?.term]);

  useEffect(() => {
    if (open && initialDraft) {
      setInputValue(initialDraft);
    }
  }, [open, initialDraft]);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const sendQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || loading) return;

    const historyPayload: TutorChatTurn[] = messages.slice(-12).map((m) => ({
      role: m.role,
      content: m.content.slice(0, 3000),
    }));

    const userMsg: RichChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    const assistantMsgId = `a-${Date.now() + 1}`;
    let streamStarted = false;

    setScopedMessages((prev) => [...prev, userMsg]);
    setInputValue("");
    setLoading(true);
    setError(null);

    try {
      const res = await askConceptTutorStream({
        token,
        nodeSlug,
        unitType,
        focusTerm,
        question: trimmed,
        history: historyPayload,
        onMeta: (meta) => {
          streamStarted = true;
          setScopedMessages((prev) => [
            ...prev,
            {
              id: assistantMsgId,
              role: "assistant",
              content: "",
              provider: meta.provider,
              modelUsed: meta.model_used,
              citations: meta.citations,
              mcpToolsUsed: meta.mcp_tools_used,
              socraticMode: meta.socratic_mode,
              isStreaming: true,
            },
          ]);
        },
        onDelta: (delta) => {
          setScopedMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? { ...m, content: m.content + delta }
                : m
            )
          );
        },
      });

      setScopedMessages((prev) => {
        const finalized: RichChatMessage = {
          id: assistantMsgId,
          role: "assistant",
          content: res.answer,
          provider: res.provider,
          modelUsed: res.model_used,
          citations: res.citations,
          mcpToolsUsed: res.mcp_tools_used,
          socraticMode: res.socratic_mode,
          isStreaming: false,
        };
        if (streamStarted || prev.some((m) => m.id === assistantMsgId)) {
          return prev.map((m) => (m.id === assistantMsgId ? finalized : m));
        }
        return [...prev, finalized];
      });
      if (res.follow_up_suggestions.length > 0) {
        setSuggestions(res.follow_up_suggestions);
      }
    } catch (err: unknown) {
      setScopedMessages((prev) =>
        prev.filter((m) => m.id !== userMsg.id && m.id !== assistantMsgId)
      );
      setInputValue(trimmed);
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível consultar o Tutor RAG agora."
      );
    } finally {
      setLoading(false);
    }
  };

  const sendQuestionRef = useRef(sendQuestion);
  sendQuestionRef.current = sendQuestion;

  useEffect(() => {
    if (!open || !externalPrompt) return;
    if (lastConsumedPromptIdRef.current === externalPrompt.id) return;
    lastConsumedPromptIdRef.current = externalPrompt.id;

    if (externalPrompt.autoSend) {
      void sendQuestionRef.current(externalPrompt.text);
    } else {
      setInputValue(externalPrompt.text);
      inputRef.current?.focus();
    }
    onExternalPromptConsumed?.();
  }, [open, externalPrompt, onExternalPromptConsumed]);

  if (!open) {
    const savedCount = messages.filter((m) => m.role === "assistant").length;
    return (
      <button
        type="button"
        onClick={onOpen}
        data-testid="floating-tutor-fab"
        aria-label="Abrir Tutor IA com RAG e MCP"
        className="fixed bottom-20 right-4 z-40 inline-flex h-12 items-center gap-2.5 rounded-full border border-accent/50 bg-accent-strong px-4 text-xs font-semibold text-white shadow-xl shadow-indigo-950/60 transition-all hover:scale-[1.02] hover:bg-indigo-500 lg:bottom-5 lg:right-5"
      >
        <span className="relative flex h-2.5 w-2.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300 opacity-75" />
          <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-400" />
        </span>
        <Bot className="h-4 w-4" />
        <span>Tutor IA</span>
        {savedCount > 0 && (
          <span
            data-testid="floating-tutor-saved-count"
            className="num rounded-full bg-white/20 px-1.5 py-0.5 text-[10px]"
          >
            {savedCount}
          </span>
        )}
      </button>
    );
  }

  return (
    <div
      data-expanded={expanded ? "true" : "false"}
      className={`fixed bottom-20 right-3 z-50 flex flex-col overflow-hidden rounded-2xl border border-line-strong bg-surface shadow-2xl shadow-black/70 transition-[width,height] duration-200 lg:bottom-5 lg:right-5 ${
        expanded
          ? "h-[min(760px,86dvh)] w-[min(640px,calc(100vw-1.5rem))]"
          : "h-[min(580px,78dvh)] w-[min(430px,calc(100vw-1.5rem))]"
      }`}
      role="dialog"
      aria-modal="false"
      aria-label="Tutor IA com RAG e MCP"
      data-testid="concept-tutor-drawer"
    >
      <div className="flex h-full w-full flex-col">
        {/* ── Header ─────────────────────────────────────────────────────── */}
        <div className="flex items-start justify-between gap-3 border-b border-line p-4 sm:p-5">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/35 bg-accent/15 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-200">
                <Bot className="h-3.5 w-3.5" />
                Tutor IA · RAG + MCP
              </span>

              {status && (
                <span
                  data-testid="tutor-runtime-badge"
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                    status.ollama_reachable
                      ? "border-emerald-400/35 bg-emerald-400/10 text-emerald-200"
                      : "border-line-strong bg-canvas text-slate-300"
                  }`}
                >
                  <Cpu className="h-3 w-3" />
                  {status.ollama_reachable
                    ? `Ollama Local (${status.configured_chat_model})`
                    : `pgvector RAG (${status.indexed_doc_chunks} docs)`}
                </span>
              )}
            </div>

            <h3 className="text-base font-semibold text-slate-50">
              {focusItem ? (
                <>
                  Aprofundando:{" "}
                  <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-sm text-indigo-200">
                    {focusItem.term}
                  </code>{" "}
                  <span className="text-sm font-normal text-slate-400">
                    ({focusItem.title})
                  </span>
                </>
              ) : (
                <span>Dúvidas sobre {nodeTitle ?? nodeSlug}</span>
              )}
            </h3>

            {status && !status.ollama_reachable && (
              <p className="text-[11px] text-slate-400">
                Ollama local offline. Instale ou inicie o{" "}
                <code className="text-indigo-200">qwen3:8b</code> na aba de
                Desenvolvedor (<code className="text-emerald-300">&gt;_</code>)
                no canto inferior esquerdo.
              </p>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {messages.length > 0 && (
              <button
                type="button"
                aria-label="Limpar conversa atual"
                title="Limpar conversa"
                data-testid="clear-tutor-chat-btn"
                onClick={() => setScopedMessages(() => [])}
                className="rounded-xl border border-line p-2 text-slate-400 transition-colors hover:border-line-strong hover:text-white"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              type="button"
              aria-label={
                expanded ? "Compactar janela do tutor" : "Expandir janela do tutor"
              }
              title={expanded ? "Modo compacto" : "Expandir janela"}
              data-testid="toggle-tutor-size-btn"
              onClick={() => setExpanded((v) => !v)}
              className="hidden rounded-xl border border-line p-2 text-slate-400 transition-colors hover:border-line-strong hover:text-white sm:inline-flex"
            >
              {expanded ? (
                <Minimize2 className="h-3.5 w-3.5" />
              ) : (
                <Maximize2 className="h-3.5 w-3.5" />
              )}
            </button>
            <button
              type="button"
              aria-label="Minimizar tutor"
              title="Minimizar (mantém conversa salva)"
              data-testid="close-tutor-drawer-btn"
              onClick={onClose}
              className="rounded-xl border border-line p-2 text-slate-400 transition-colors hover:border-line-strong hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* ── Conversation Area ──────────────────────────────────────────── */}
        <div
          ref={conversationRef}
          data-testid="tutor-conversation-area"
          className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5"
        >
          {/* Card context anchor */}
          {focusItem && (
            <div className="rounded-xl border border-line bg-canvas/80 p-3.5 text-xs space-y-1.5">
              <p className="font-medium text-slate-200">
                Resumo base do card:
              </p>
              <p className="leading-relaxed text-slate-400">
                {focusItem.explanation}
              </p>
            </div>
          )}

          {messages.length === 0 && (
            <div className="space-y-3 rounded-2xl border border-dashed border-line-strong bg-canvas/40 p-4">
              <div className="flex items-start gap-2.5 text-xs text-slate-300">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                <p className="leading-relaxed">
                  <strong>Sem alucinação:</strong> cada resposta consulta o
                  código desta etapa via <strong>MCP</strong> e busca a
                  documentação oficial no <strong>PostgreSQL pgvector</strong>.
                  Escolha uma sugestão abaixo ou digite qualquer pergunta livre!
                </p>
              </div>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              data-testid={`tutor-msg-${msg.role}`}
              className={`flex flex-col ${
                msg.role === "user" ? "items-end" : "items-start"
              }`}
            >
              <div
                className={`max-w-[92%] rounded-2xl px-4 py-3 text-xs sm:text-[13px] ${
                  msg.role === "user"
                    ? "bg-accent-strong text-white"
                    : "border border-line bg-canvas text-slate-200"
                }`}
              >
                {msg.role === "assistant" ? (
                  <>
                    {renderFormattedMarkdown(msg.content)}
                    {msg.isStreaming && (
                      <span
                        data-testid="tutor-streaming-cursor"
                        className="ml-1 inline-block h-3.5 w-1.5 animate-pulse rounded-sm bg-accent align-middle"
                      />
                    )}
                  </>
                ) : (
                  msg.content
                )}

                {msg.role === "assistant" && (
                  <div className="mt-3 space-y-2 border-t border-line pt-2.5">
                    <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                      <span className="inline-flex items-center gap-1 rounded bg-white/[0.05] px-1.5 py-0.5">
                        <Cpu className="h-3 w-3 text-accent" />
                        {providerLabel(msg.provider, msg.modelUsed)}
                      </span>
                      {msg.mcpToolsUsed && msg.mcpToolsUsed.length > 0 && (
                        <span className="inline-flex items-center gap-1 rounded bg-white/[0.05] px-1.5 py-0.5">
                          <Wrench className="h-3 w-3 text-emerald-300" />
                          MCP: {msg.mcpToolsUsed.length} tools
                        </span>
                      )}
                      {msg.socraticMode && (
                        <span className="rounded bg-amber-400/15 px-1.5 py-0.5 text-amber-200">
                          Modo Socrático (sem spoiler)
                        </span>
                      )}
                    </div>

                    {msg.citations && msg.citations.length > 0 && (
                      <div className="space-y-1">
                        <p className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                          <BookOpenCheck className="h-3 w-3 text-emerald-300" />
                          Fontes oficiais consultadas (RAG):
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {msg.citations.map((cit) => (
                            <a
                              key={cit.slug}
                              href={cit.source_url}
                              target="_blank"
                              rel="noreferrer"
                              data-testid={`rag-citation-${cit.slug}`}
                              className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-0.5 text-[10px] text-indigo-200 transition-colors hover:border-accent/50 hover:text-white"
                            >
                              <span className="truncate max-w-[210px]">
                                {cit.source_name}
                              </span>
                              <ExternalLink className="h-2.5 w-2.5 shrink-0" />
                            </a>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && !messages.some((m) => m.isStreaming) && (
            <div className="inline-flex items-center gap-2 rounded-2xl border border-line bg-canvas px-4 py-3 text-xs text-slate-400">
              <Sparkles className="h-3.5 w-3.5 animate-pulse text-accent" />
              Consultando contexto MCP + documentação no pgvector...
            </div>
          )}

          {error && (
            <div className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          {/* Optional quick suggestion pills */}
          {!loading && suggestions.length > 0 && (
            <div className="space-y-1.5 pt-1">
              <p className="text-[11px] font-medium text-slate-500">
                Sugestões rápidas (ou escreva sua própria pergunta abaixo):
              </p>
              <div className="flex flex-wrap gap-1.5">
                {suggestions.map((sug, idx) => (
                  <button
                    key={idx}
                    type="button"
                    data-testid={`tutor-suggestion-${idx}`}
                    onClick={() => void sendQuestion(sug)}
                    className="rounded-xl border border-line bg-canvas/80 px-3 py-1.5 text-left text-xs text-slate-300 transition-colors hover:border-accent/50 hover:text-white"
                  >
                    {sug}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div ref={scrollEndRef} />
        </div>

        {/* ── Open-Ended Chat Input ──────────────────────────────────────── */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuestion(inputValue);
          }}
          className="border-t border-line bg-canvas/90 p-3.5 sm:p-4"
        >
          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              rows={2}
              value={inputValue}
              data-testid="tutor-chat-input"
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void sendQuestion(inputValue);
                }
              }}
              placeholder="Digite qualquer dúvida sobre o código ou conceito... (Enter envia)"
              className="min-h-[44px] flex-1 resize-none rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-xs sm:text-sm text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading || !inputValue.trim()}
              data-testid="tutor-chat-send-btn"
              className="inline-flex h-11 shrink-0 items-center gap-1.5 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              Enviar
            </button>
          </div>
        </form>
      </div>

      <SelectionTutorPopover
        containerRef={conversationRef}
        excludeSelector="input, textarea, button, a"
        disabled={loading}
        testId="tutor-selection-ask-pill"
        onExplainDirectly={(snippet) => {
          void sendQuestion(formatExplainSelectionPrompt(snippet));
        }}
        onQuoteInInput={(snippet) => {
          const quote = formatQuoteSelectionDraft(snippet);
          setInputValue((prev) =>
            prev.trim() ? `${prev.trim()}\n\n${quote}` : quote
          );
          inputRef.current?.focus();
        }}
      />
    </div>
  );
}
