"use client";

import { useEffect, useState } from "react";
import { Copy, Minus, Network, Square, X } from "lucide-react";
import {
  isTauriDesktop,
  isWindowMaximized,
  windowClose,
  windowMinimize,
  windowToggleMaximize,
} from "@/lib/desktop-bridge";

export function DesktopTitlebar() {
  const [desktop, setDesktop] = useState(false);
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
    const active = isTauriDesktop();
    setDesktop(active);
    if (!active) return;

    void isWindowMaximized().then(setMaximized).catch(() => {});

    const onResize = () => {
      void isWindowMaximized().then(setMaximized).catch(() => {});
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  if (!desktop) return null;

  return (
    <div
      data-testid="desktop-titlebar"
      className="fixed inset-x-0 top-0 z-50 flex h-9 select-none items-center justify-between border-b border-line bg-canvas/95 backdrop-blur-xl"
    >
      {/* Draggable region */}
      <div
        data-tauri-drag-region
        onDoubleClick={() => {
          void windowToggleMaximize().then(setMaximized);
        }}
        className="flex h-full flex-1 items-center gap-2.5 pl-3.5 pr-4"
      >
        <span
          data-tauri-drag-region
          className="flex h-5 w-5 items-center justify-center rounded-md bg-accent-strong text-white"
        >
          <Network className="h-3 w-3" />
        </span>
        <span
          data-tauri-drag-region
          className="text-xs font-semibold tracking-tight text-slate-200"
        >
          Backend Cognitive Lab
        </span>
        <span
          data-tauri-drag-region
          className="hidden items-center gap-1.5 rounded-full border border-emerald-400/20 bg-emerald-400/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300 sm:inline-flex"
        >
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
          Motor Local
        </span>
      </div>

      {/* Native Windows 11-styled Window Controls */}
      <div className="flex h-full items-stretch">
        <button
          type="button"
          onClick={() => void windowMinimize()}
          aria-label="Minimizar janela"
          className="flex w-11 items-center justify-center text-slate-400 transition-colors hover:bg-white/8 hover:text-slate-100"
        >
          <Minus className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          onClick={() => void windowToggleMaximize().then(setMaximized)}
          aria-label={maximized ? "Restaurar janela" : "Maximizar janela"}
          className="flex w-11 items-center justify-center text-slate-400 transition-colors hover:bg-white/8 hover:text-slate-100"
        >
          {maximized ? (
            <Copy className="h-3 w-3 -scale-x-100" />
          ) : (
            <Square className="h-3 w-3" />
          )}
        </button>
        <button
          type="button"
          onClick={() => void windowClose()}
          aria-label="Fechar aplicativo"
          className="flex w-12 items-center justify-center text-slate-400 transition-colors hover:bg-rose-600 hover:text-white"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
