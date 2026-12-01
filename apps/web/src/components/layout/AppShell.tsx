"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ArrowLeft,
  BarChart3,
  BookOpenCheck,
  CalendarDays,
  CloudUpload,
  FileText,
  HelpCircle,
  Home,
  Info,
  Map as MapIcon,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Repeat,
  Search,
  Sprout,
  Sun,
  Terminal,
  UserCheck,
  Wifi,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { CommandPalette } from "@/components/layout/CommandPalette";
import { DesktopTitlebar } from "@/components/layout/DesktopTitlebar";
import { UpdatePromptBanner } from "@/components/layout/UpdatePromptBanner";
import { OnboardingDiagnosticModal } from "@/components/onboarding/OnboardingDiagnosticModal";
import { usePwaStatus } from "@/components/pwa/PwaProvider";
import { FocusStudyTimer } from "@/components/study/FocusStudyTimer";
import { useAuth } from "@/lib/auth-context";
import { isTauriDesktop } from "@/lib/desktop-bridge";
import {
  useReadingComfort,
  type CodeFontScale,
} from "@/lib/reading-comfort";
import type { ExperienceLevel } from "@/lib/types";

const SIDEBAR_KEY = "bcl_sidebar_collapsed_v1";

interface NavItem {
  href: string;
  label: string;
  mobileLabel?: string;
  icon: LucideIcon;
}

const LEVEL_LABEL: Record<ExperienceLevel, string> = {
  zero: "Do zero · Fase 0",
  beginner: "Iniciante",
  intermediate: "Intermediário",
};

function isRouteActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  if (href.startsWith("/study/")) return pathname.startsWith("/study");
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({
  children,
  focusMode = false,
  focusLabel,
  focusNodeSlug,
}: {
  children: React.ReactNode;
  focusMode?: boolean;
  focusLabel?: string;
  focusNodeSlug?: string;
}) {
  const pathname = usePathname();
  const { user, openOnboarding } = useAuth();
  const { pendingSyncCount, syncOfflineGrades, isSyncing } = usePwaStatus();
  const { codeFontScale, setCodeFontScale, warmNight, toggleWarmNight } =
    useReadingComfort();
  const [isOnline, setIsOnline] = useState(true);
  const [collapsed, setCollapsed] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [isDesktop, setIsDesktop] = useState(false);

  useEffect(() => {
    setIsDesktop(isTauriDesktop());
    try {
      setCollapsed(window.localStorage.getItem(SIDEBAR_KEY) === "1");
    } catch {
      // ignore storage access errors
    }
  }, []);

  useEffect(() => {
    setIsOnline(navigator.onLine);
    const onOnline = () => setIsOnline(true);
    const onOffline = () => setIsOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  const toggleSidebar = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_KEY, next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  const studySlug =
    user?.experience_level === "zero" ? "web-real-life" : "internet-basics";

  const desktopNav: NavItem[] = [
    { href: "/", label: "Início", icon: Home },
    { href: "/roadmap", label: "Mapa de estudo", icon: MapIcon },
    {
      href: `/study/${studySlug}`,
      label: "Estudo ativo",
      icon: BookOpenCheck,
    },
    { href: "/review", label: "Revisão do dia", icon: Repeat },
    { href: "/doubts", label: "Dúvidas", icon: HelpCircle },
    { href: "/summaries", label: "Resumos PDF", icon: FileText },
    { href: "/calendar", label: "Calendário", icon: CalendarDays },
    { href: "/dashboard", label: "Dashboard", icon: BarChart3 },
    { href: "/profile", label: "Perfil e nível", icon: UserCheck },
    { href: "/about", label: "Sobre", icon: Info },
  ];

  const mobileNav: NavItem[] = [
    { href: "/", label: "Hoje", icon: Home },
    { href: "/roadmap", label: "Mapa", icon: MapIcon },
    { href: `/study/${studySlug}`, label: "Estudo", icon: BookOpenCheck },
    { href: "/review", label: "Revisão", icon: Repeat },
    { href: "/doubts", label: "Dúvidas", icon: HelpCircle },
    { href: "/summaries", label: "Resumos PDF", icon: FileText },
    { href: "/calendar", label: "Calendário", icon: CalendarDays },
  ];

  const sidebarPad = focusMode
    ? ""
    : collapsed
      ? "lg:pl-[76px]"
      : "lg:pl-[248px]";

  return (
    <div
      className={`min-h-dvh bg-canvas text-slate-200 ${isDesktop ? "pt-9" : ""}`}
    >
      <DesktopTitlebar />

      {/* ── Sidebar (desktop) ─────────────────────────────────────────── */}
      {!focusMode && (
        <aside
          aria-label="Navegação principal"
          data-testid="desktop-sidebar"
          className={`fixed bottom-0 left-0 z-40 hidden flex-col border-r border-line bg-canvas transition-[width] duration-200 lg:flex ${
            isDesktop ? "top-9" : "top-0"
          } ${collapsed ? "w-[76px]" : "w-[248px]"}`}
        >
          <div
            className={`flex h-16 items-center ${
              collapsed ? "justify-center" : "gap-3 px-5"
            }`}
          >
            <Link
              href="/"
              className="flex items-center gap-3"
              title="Backend Cognitive Lab"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent-strong text-white shadow-lg shadow-accent-strong/20">
                <Network className="h-[18px] w-[18px]" />
              </span>
              {!collapsed && (
                <span className="text-[15px] font-semibold tracking-tight text-slate-50">
                  Cognitive Lab
                </span>
              )}
            </Link>
          </div>

          <nav className="flex-1 space-y-1 px-3 py-2">
            {desktopNav.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={item.label}
                  aria-current={active ? "page" : undefined}
                  className={`group flex h-10 items-center rounded-xl text-sm font-medium transition-colors ${
                    collapsed ? "justify-center" : "gap-3 px-3"
                  } ${
                    active
                      ? "bg-accent/10 text-indigo-200"
                      : "text-slate-400 hover:bg-white/5 hover:text-slate-100"
                  }`}
                >
                  <Icon
                    className={`h-[18px] w-[18px] shrink-0 ${
                      active ? "text-accent" : ""
                    }`}
                  />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </Link>
              );
            })}
          </nav>

          <div className="space-y-3 border-t border-line p-3">
            {!collapsed && user && (
              <div className="rounded-xl border border-line bg-surface px-3 py-2.5">
                <p className="text-[11px] uppercase tracking-wide text-slate-500">
                  Seu nível
                </p>
                <p className="mt-0.5 flex items-center gap-1.5 text-sm font-medium text-slate-100">
                  {user.experience_level === "zero" && (
                    <Sprout className="h-3.5 w-3.5 text-emerald-300" />
                  )}
                  {LEVEL_LABEL[user.experience_level]}
                </p>
              </div>
            )}
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={toggleSidebar}
                aria-label={collapsed ? "Expandir menu" : "Recolher menu"}
                data-testid="sidebar-toggle"
                className={`flex h-9 flex-1 items-center rounded-xl text-xs font-medium text-slate-400 transition-colors hover:bg-white/5 hover:text-slate-100 ${
                  collapsed ? "justify-center" : "gap-2.5 px-3"
                }`}
              >
                {collapsed ? (
                  <PanelLeftOpen className="h-4 w-4" />
                ) : (
                  <>
                    <PanelLeftClose className="h-4 w-4" />
                    Recolher menu
                  </>
                )}
              </button>
              {!collapsed && (
                <Link
                  href="/dev"
                  data-testid="developer-tools-link"
                  title="Ferramentas do Desenvolvedor (IA / Ollama / SQLite)"
                  aria-label="Ferramentas do Desenvolvedor"
                  className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition-colors ${
                    isRouteActive(pathname, "/dev")
                      ? "bg-accent/15 text-accent"
                      : "text-slate-600 opacity-50 hover:bg-white/5 hover:text-slate-300 hover:opacity-100"
                  }`}
                >
                  <Terminal className="h-3.5 w-3.5" />
                </Link>
              )}
            </div>
          </div>
        </aside>
      )}

      <div className={`flex min-h-dvh flex-col ${sidebarPad}`}>
        {/* ── Top bar ─────────────────────────────────────────────────── */}
        <header
          className={`sticky z-30 border-b border-line bg-canvas/80 backdrop-blur-xl ${
            isDesktop ? "top-9" : "top-0"
          }`}
        >
          <div className="flex h-14 items-center justify-between gap-3 px-4 sm:px-6 lg:h-16 lg:px-10">
            <div className="flex min-w-0 items-center gap-3">
              {focusMode ? (
                <>
                  <Link
                    href="/roadmap"
                    data-testid="exit-focus-link"
                    className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line px-2.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Mapa de estudo</span>
                    <span className="sm:hidden">Mapa</span>
                  </Link>
                  {focusLabel && (
                    <span className="hidden truncate text-sm text-slate-400 md:block">
                      {focusLabel}
                    </span>
                  )}
                </>
              ) : (
                <Link
                  href="/"
                  className="flex items-center gap-2.5 lg:hidden"
                  title="Backend Cognitive Lab"
                >
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-strong text-white">
                    <Network className="h-4 w-4" />
                  </span>
                  <span className="text-sm font-semibold tracking-tight text-slate-50">
                    Cognitive Lab
                  </span>
                </Link>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                data-testid="command-palette-trigger"
                title="Abrir Paleta de Comandos (Ctrl + K)"
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-slate-400 transition-colors hover:border-line-strong hover:text-slate-100"
              >
                <Search className="h-3.5 w-3.5" />
                <span className="hidden xl:inline">Ir para...</span>
                <kbd className="hidden rounded border border-line-strong bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-slate-400 sm:inline-block">
                  Ctrl K
                </kbd>
              </button>

              {focusMode && <FocusStudyTimer nodeSlug={focusNodeSlug} />}

              {focusMode && (
                <div
                  data-testid="code-font-scale-controls"
                  className="hidden h-9 items-center gap-0.5 rounded-lg border border-line bg-surface px-1 md:inline-flex"
                  title="Tamanho da fonte do código"
                >
                  {(
                    [
                      { key: "sm", label: "A-" },
                      { key: "md", label: "A" },
                      { key: "lg", label: "A+" },
                    ] as { key: CodeFontScale; label: string }[]
                  ).map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      data-testid={`code-font-size-${opt.key}`}
                      onClick={() => setCodeFontScale(opt.key)}
                      className={`h-7 rounded-md px-2 font-mono text-[11px] font-medium transition-colors ${
                        codeFontScale === opt.key
                          ? "bg-accent/20 text-indigo-100"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              )}

              <button
                type="button"
                onClick={toggleWarmNight}
                data-testid="toggle-warm-night-btn"
                title={
                  warmNight
                    ? "Voltar ao tema escuro padrão"
                    : "Ativar Modo Luz Noturna (tons quentes)"
                }
                className={`inline-flex h-9 w-9 items-center justify-center rounded-lg border transition-colors ${
                  warmNight
                    ? "border-amber-400/35 bg-amber-400/12 text-amber-200"
                    : "border-line text-slate-400 hover:border-line-strong hover:text-slate-100"
                }`}
              >
                {warmNight ? (
                  <Sun className="h-3.5 w-3.5" />
                ) : (
                  <Moon className="h-3.5 w-3.5" />
                )}
              </button>

              {!focusMode && (
                <Link
                  href="/dashboard"
                  title="Dashboard de Retenção"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-line text-slate-400 transition-colors hover:border-line-strong hover:text-slate-100 lg:hidden"
                >
                  <BarChart3 className="h-4 w-4" />
                </Link>
              )}

              {pendingSyncCount > 0 && (
                <button
                  type="button"
                  onClick={() => void syncOfflineGrades()}
                  disabled={isSyncing || !isOnline}
                  title="Sincronizar revisões gravadas offline"
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-amber-400/30 bg-amber-400/10 px-2.5 text-xs font-semibold text-amber-200"
                >
                  <CloudUpload className="h-3.5 w-3.5" />
                  <span className="num">{pendingSyncCount}</span>
                </button>
              )}

              <button
                type="button"
                onClick={openOnboarding}
                data-testid="header-diagnostic-btn"
                title="Diagnóstico de ponto de partida"
                className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                  user?.experience_level === "zero"
                    ? "border-emerald-400/25 bg-emerald-400/10 text-emerald-200"
                    : "border-line text-slate-300 hover:border-line-strong hover:text-white"
                }`}
              >
                <Sprout className="h-3.5 w-3.5 shrink-0 text-emerald-300" />
                <span className="hidden md:inline">
                  {user?.experience_level === "zero"
                    ? "Modo Zero (Fase 0)"
                    : "Diagnóstico"}
                </span>
              </button>

              <span
                title={isOnline ? "Conectado à API" : "Modo offline ativo"}
                className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium ${
                  isOnline
                    ? "border-line text-slate-400"
                    : "border-amber-400/30 bg-amber-400/10 text-amber-200"
                }`}
              >
                {isOnline ? (
                  <>
                    <Wifi className="h-3.5 w-3.5 text-emerald-300" />
                    <span className="hidden xl:inline">Online</span>
                  </>
                ) : (
                  <>
                    <WifiOff className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Offline</span>
                  </>
                )}
              </span>

              <Link
                href="/profile"
                data-testid="authenticated-user-pill"
                title="Configurações de nível e estudo local"
                className="inline-flex h-9 items-center gap-2 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong"
              >
                <UserCheck className="h-3.5 w-3.5 shrink-0 text-accent" />
                <span className="hidden max-w-[140px] truncate sm:inline">
                  {user?.name ?? "Estudante Local"}
                </span>
              </Link>
            </div>
          </div>
        </header>

        <UpdatePromptBanner />

        {/* ── Conteúdo ────────────────────────────────────────────────── */}
        <main
          className={
            focusMode
              ? "mx-auto w-full max-w-[1600px] flex-1 px-4 pb-16 pt-6 sm:px-6 xl:px-6 lg:pt-8"
              : "mx-auto w-full max-w-6xl flex-1 px-4 pb-28 pt-6 sm:px-6 lg:px-10 lg:pb-14 lg:pt-10"
          }
        >
          {children}
        </main>
      </div>

      <OnboardingDiagnosticModal />
      <CommandPalette
        open={paletteOpen}
        onOpen={() => setPaletteOpen(true)}
        onClose={() => setPaletteOpen(false)}
      />

      {/* ── Bottom bar (mobile) ───────────────────────────────────────── */}
      {!focusMode && (
        <nav
          aria-label="Navegação Mobile"
          data-testid="mobile-bottom-bar"
          className="pb-safe fixed inset-x-0 bottom-0 z-40 border-t border-line bg-canvas/95 backdrop-blur-xl lg:hidden"
        >
          <div className="mx-auto grid max-w-md grid-cols-6">
            {mobileNav.map((item) => {
              const Icon = item.icon;
              const active = isRouteActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={`relative flex min-h-[56px] flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors ${
                    active ? "text-indigo-200" : "text-slate-500"
                  }`}
                >
                  {active && (
                    <span className="absolute top-0 h-0.5 w-8 rounded-full bg-accent" />
                  )}
                  <Icon
                    className={`h-5 w-5 ${active ? "text-accent" : ""}`}
                  />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </div>
        </nav>
      )}
    </div>
  );
}
