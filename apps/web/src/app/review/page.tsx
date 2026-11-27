import { AppShell } from "@/components/layout/AppShell";
import { InterleavedCard } from "@/components/review/InterleavedCard";

export default function ReviewPage() {
  return (
    <AppShell>
      <div className="space-y-6">
        <div className="mx-auto max-w-2xl space-y-2">
          <p className="text-xs font-medium text-accent">
            Revisão do dia · FSRS + intercalação
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Fila de revisão
          </h1>
          <p className="text-sm leading-relaxed text-slate-400">
            Tópicos misturados de propósito. Marque sua confiança antes de
            revelar o gabarito para calibrar sua metacognição.
          </p>
        </div>

        <InterleavedCard />
      </div>
    </AppShell>
  );
}
