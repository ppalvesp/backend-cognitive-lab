import Link from "next/link";
import { CalendarDays } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { RetentionDashboard } from "@/components/dashboard/RetentionDashboard";

export default function DashboardPage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-2">
            <p className="text-xs font-medium text-accent">Dashboard</p>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
              Retenção e calibração
            </h1>
            <p className="max-w-2xl text-sm leading-relaxed text-slate-400">
              Veja o que está fresco na memória, o que está esfriando e o quanto
              sua confiança combina com o seu desempenho real.
            </p>
          </div>
          <Link
            href="/calendar"
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-surface px-4 text-xs font-semibold text-slate-200 transition-colors hover:border-line-strong hover:text-white"
          >
            <CalendarDays className="h-4 w-4 text-accent" />
            Calendário e metas de horas
          </Link>
        </div>

        <RetentionDashboard />
      </div>
    </AppShell>
  );
}
