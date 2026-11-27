import { Lightbulb } from "lucide-react";
import type { ScienceRef } from "@/lib/types";

export function ScienceTipCard({ scienceRef }: { scienceRef: ScienceRef | null }) {
  if (!scienceRef) return null;

  return (
    <aside className="rounded-xl border border-violet-500/30 bg-violet-950/20 p-3.5 text-xs">
      <div className="flex items-start gap-2.5">
        <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-violet-400" />
        <div className="space-y-1">
          <p className="font-semibold text-violet-200">
            Evidência Cognitiva · {scienceRef.authors} ({scienceRef.year})
          </p>
          <p className="leading-relaxed text-slate-300">{scienceRef.ui_tip}</p>
        </div>
      </div>
    </aside>
  );
}
