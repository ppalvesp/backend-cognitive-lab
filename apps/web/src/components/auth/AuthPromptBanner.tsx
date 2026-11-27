"use client";

import Link from "next/link";
import { ShieldAlert, Zap } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/lib/auth-context";

export function AuthPromptBanner({ contextLabel }: { contextLabel: string }) {
  const { user, quickStartSession } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) return null;

  const handleQuick = async () => {
    setBusy(true);
    setError(null);
    try {
      await quickStartSession();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao iniciar sessão");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-2xl border border-indigo-500/40 bg-indigo-950/30 p-4 sm:p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-indigo-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Autenticação necessária para salvar {contextLabel}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-300">
              Inicie uma conta real no PostgreSQL em 1 clique para destravar o
              portão de pré-teste, salvar logs metacognitivos e agendar revisões
              FSRS, ou entre com seu e-mail.
            </p>
            {error && (
              <p className="mt-1 text-xs font-mono text-rose-300">{error}</p>
            )}
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleQuick}
            disabled={busy}
            data-testid="banner-quick-auth-btn"
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow hover:bg-indigo-500 disabled:opacity-60 cursor-pointer"
          >
            <Zap className="h-3.5 w-3.5" />
            {busy ? "Registrando..." : "Criar Sessão Real (1-Clique)"}
          </button>
          <Link
            href="/profile"
            className="inline-flex items-center rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-slate-600"
          >
            Login / Cadastro
          </Link>
        </div>
      </div>
    </div>
  );
}
