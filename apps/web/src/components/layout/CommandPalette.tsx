"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  BarChart3,
  BookOpenCheck,
  Bot,
  CalendarDays,
  Command,
  HelpCircle,
  Home,
  Info,
  Map as MapIcon,
  Moon,
  Repeat,
  Search,
  Sprout,
  Sun,
  Type,
  UserCheck,
  type LucideIcon,
} from "lucide-react";
import { fetchRoadmapGraph } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  useReadingComfort,
  type CodeFontScale,
} from "@/lib/reading-comfort";

interface PaletteItem {
  id: string;
  group: "Navegação" | "Módulos (0.1 – 1.3)" | "Conforto & Ações";
  label: string;
  hint?: string;
  keywords: string;
  icon: LucideIcon;
  shortcut?: string;
  onSelect: () => void;
}

const CORE_MODULES: { slug: string; label: string; phase: number }[] = [
  { slug: "web-real-life", label: "0.1 Como a web funciona", phase: 0 },
  { slug: "programming-logic-basics", label: "0.2 Lógica sem medo", phase: 0 },
  { slug: "developer-ecosystem", label: "0.3 Ecossistema do dev", phase: 0 },
  { slug: "internet-basics", label: "1.1 Internet e TCP", phase: 1 },
  { slug: "http-https", label: "1.2 HTTP e HTTPS", phase: 1 },
  { slug: "dns-and-hosting", label: "1.3 DNS e hospedagem", phase: 1 },
];

export function CommandPalette({
  open,
  onOpen,
  onClose,
}: {
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
}) {
  const router = useRouter();
  const { token, user, openOnboarding } = useAuth();
  const { codeFontScale, setCodeFontScale, warmNight, toggleWarmNight } =
    useReadingComfort();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [extraModules, setExtraModules] = useState<
    { slug: string; label: string; phase: number }[]
  >([]);
  const inputRef = useRef<HTMLInputElement | null>(null);

  // Global Ctrl+K / Cmd+K shortcut
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (open) {
          onClose();
        } else {
          onOpen();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onOpen, onClose]);

  // Focus input & load extra roadmap nodes lazily when opened
  useEffect(() => {
    if (!open) {
      setQuery("");
      setActiveIndex(0);
      return;
    }
    const timer = window.setTimeout(() => {
      inputRef.current?.focus();
    }, 10);

    if (token && extraModules.length === 0) {
      fetchRoadmapGraph(token)
        .then((res) => {
          const coreSlugs = new Set(CORE_MODULES.map((m) => m.slug));
          const others = res.nodes
            .filter((n) => !coreSlugs.has(n.slug))
            .map((n) => ({
              slug: n.slug,
              label: n.title,
              phase: n.phase,
            }));
          if (others.length > 0) {
            setExtraModules(others);
          }
        })
        .catch(() => {
          // keep core modules silently
        });
    }

    return () => window.clearTimeout(timer);
  }, [open, token, extraModules.length]);

  const studySlug =
    user?.experience_level === "zero" ? "web-real-life" : "internet-basics";

  const items = useMemo<PaletteItem[]>(() => {
    const go = (href: string) => () => {
      onClose();
      router.push(href);
    };

    const navItems: PaletteItem[] = [
      {
        id: "nav-home",
        group: "Navegação",
        label: "Hoje (Cockpit Pessoal)",
        hint: "/",
        keywords: "inicio home cockpit hoje",
        icon: Home,
        onSelect: go("/"),
      },
      {
        id: "nav-roadmap",
        group: "Navegação",
        label: "Mapa de Estudo (Roadmap)",
        hint: "/roadmap",
        keywords: "mapa roadmap grafo fases",
        icon: MapIcon,
        onSelect: go("/roadmap"),
      },
      {
        id: "nav-study",
        group: "Navegação",
        label: "Estudo Ativo",
        hint: `/study/${studySlug}`,
        keywords: "estudo ativo modulo focado",
        icon: BookOpenCheck,
        onSelect: go(`/study/${studySlug}`),
      },
      {
        id: "nav-review",
        group: "Navegação",
        label: "Revisão do Dia (FSRS)",
        hint: "/review",
        keywords: "revisao fsrs flashcards",
        icon: Repeat,
        onSelect: go("/review"),
      },
      {
        id: "nav-doubts",
        group: "Navegação",
        label: "Dúvidas & Principais Fraquezas",
        hint: "/doubts",
        keywords: "duvidas erros fraquezas conceitos professor tutor",
        icon: HelpCircle,
        onSelect: go("/doubts"),
      },
      {
        id: "nav-calendar",
        group: "Navegação",
        label: "Calendário de Estudo",
        hint: "/calendar",
        keywords: "calendario horas meta sessoes",
        icon: CalendarDays,
        onSelect: go("/calendar"),
      },
      {
        id: "nav-dashboard",
        group: "Navegação",
        label: "Dashboard de Retenção",
        hint: "/dashboard",
        keywords: "dashboard metricas retencao grafico",
        icon: BarChart3,
        onSelect: go("/dashboard"),
      },
      {
        id: "nav-profile",
        group: "Navegação",
        label: "Perfil & Nível",
        hint: "/profile",
        keywords: "perfil nivel configuracoes",
        icon: UserCheck,
        onSelect: go("/profile"),
      },
      {
        id: "nav-about",
        group: "Navegação",
        label: "Sobre (Guia & Nota do Criador)",
        hint: "/about",
        keywords: "sobre ajuda guia como usar criador ciencia",
        icon: Info,
        onSelect: go("/about"),
      },
    ];

    const moduleItems: PaletteItem[] = [...CORE_MODULES, ...extraModules].map(
      (mod) => ({
        id: `mod-${mod.slug}`,
        group: "Módulos (0.1 – 1.3)",
        label: mod.label,
        hint: `Fase ${mod.phase}`,
        keywords: `modulo fase ${mod.phase} ${mod.label} ${mod.slug}`,
        icon: BookOpenCheck,
        onSelect: go(`/study/${mod.slug}`),
      })
    );

    const fontOptions: { key: CodeFontScale; label: string }[] = [
      { key: "sm", label: "Fonte do Código: Compacta (13px)" },
      { key: "md", label: "Fonte do Código: Confortável (14.5px)" },
      { key: "lg", label: "Fonte do Código: Grande (16px)" },
    ];

    const actionItems: PaletteItem[] = [
      {
        id: "act-warm-night",
        group: "Conforto & Ações",
        label: warmNight
          ? "Desativar Luz Noturna (Tema Escuro Padrão)"
          : "Ativar Luz Noturna (Warm Dark)",
        hint: warmNight ? "Ativo" : "Desligado",
        keywords: "luz noturna warm dark tema conforto ocular",
        icon: warmNight ? Sun : Moon,
        onSelect: () => {
          toggleWarmNight();
          onClose();
        },
      },
      ...fontOptions.map((f) => ({
        id: `act-font-${f.key}`,
        group: "Conforto & Ações" as const,
        label: f.label,
        hint: codeFontScale === f.key ? "Atual" : undefined,
        keywords: `fonte codigo tamanho ${f.label}`,
        icon: Type,
        onSelect: () => {
          setCodeFontScale(f.key);
          onClose();
        },
      })),
      {
        id: "act-tutor",
        group: "Conforto & Ações",
        label: "Abrir Tutor IA (RAG)",
        hint: "Estudo",
        keywords: "tutor ia chat rag perguntar duvida",
        icon: Bot,
        onSelect: () => {
          onClose();
          if (window.location.pathname.startsWith("/study/")) {
            window.dispatchEvent(new CustomEvent("bcl:open-tutor"));
          } else {
            router.push(`/study/${studySlug}`);
          }
        },
      },
      {
        id: "act-diagnostic",
        group: "Conforto & Ações",
        label: "Abrir Diagnóstico de Ponto de Partida",
        keywords: "diagnostico nivel onboarding fase 0",
        icon: Sprout,
        onSelect: () => {
          onClose();
          openOnboarding();
        },
      },
    ];

    return [...navItems, ...moduleItems, ...actionItems];
  }, [
    router,
    onClose,
    studySlug,
    extraModules,
    warmNight,
    toggleWarmNight,
    codeFontScale,
    setCodeFontScale,
    openOnboarding,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (it) =>
        it.label.toLowerCase().includes(q) ||
        it.keywords.toLowerCase().includes(q) ||
        (it.hint && it.hint.toLowerCase().includes(q))
    );
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const safeIndex =
    filtered.length === 0 ? -1 : Math.min(activeIndex, filtered.length - 1);

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev + 1) % filtered.length);
      }
      return;
    }
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (filtered.length > 0) {
        setActiveIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
      return;
    }
    if (e.key === "Enter" && safeIndex >= 0 && filtered[safeIndex]) {
      e.preventDefault();
      filtered[safeIndex].onSelect();
    }
  };

  // Group filtered items preserving order
  const groups: PaletteItem["group"][] = [
    "Navegação",
    "Módulos (0.1 – 1.3)",
    "Conforto & Ações",
  ];

  return (
    <div
      data-testid="command-palette-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="Paleta de Comandos"
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 px-4 pt-[12vh] backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-xl overflow-hidden rounded-2xl border border-line-strong bg-overlay shadow-2xl shadow-black/70">
        <div className="flex items-center gap-3 border-b border-line px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-slate-400" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleInputKeyDown}
            data-testid="command-palette-input"
            placeholder="Ir para módulo (0.1 – 1.3), revisão, calendário, conforto..."
            className="w-full bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          <kbd className="hidden shrink-0 rounded border border-line-strong bg-surface px-1.5 py-0.5 font-mono text-[10px] text-slate-400 sm:inline-block">
            ESC
          </kbd>
        </div>

        <div className="max-h-[56vh] overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500">
              Nenhum comando encontrado para &ldquo;{query}&rdquo;.
            </div>
          ) : (
            groups.map((groupName) => {
              const groupItems = filtered.filter((i) => i.group === groupName);
              if (groupItems.length === 0) return null;
              return (
                <div key={groupName} className="mb-2 last:mb-0">
                  <p className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {groupName}
                  </p>
                  <div className="space-y-0.5">
                    {groupItems.map((item) => {
                      const idx = filtered.indexOf(item);
                      const isActive = idx === safeIndex;
                      const Icon = item.icon;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          data-testid={`palette-item-${item.id}`}
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={item.onSelect}
                          className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-xs transition-colors ${
                            isActive
                              ? "bg-accent/15 text-indigo-100"
                              : "text-slate-300 hover:bg-white/5"
                          }`}
                        >
                          <span className="flex min-w-0 items-center gap-2.5">
                            <Icon
                              className={`h-4 w-4 shrink-0 ${
                                isActive ? "text-accent" : "text-slate-400"
                              }`}
                            />
                            <span className="truncate font-medium">
                              {item.label}
                            </span>
                          </span>
                          {item.hint && (
                            <span className="ml-3 shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                              {item.hint}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="flex items-center justify-between border-t border-line bg-surface/60 px-4 py-2 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1.5">
            <Command className="h-3 w-3 text-accent" />
            <span>↑↓ navegar · Enter abrir</span>
          </span>
          <span className="font-mono">Ctrl + K</span>
        </div>
      </div>
    </div>
  );
}
