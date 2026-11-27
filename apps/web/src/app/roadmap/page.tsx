import { AppShell } from "@/components/layout/AppShell";
import { RoadmapGraph } from "@/components/roadmap/RoadmapGraph";

export default function RoadmapPage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <div className="space-y-2">
          <p className="text-xs font-medium text-accent">Mapa de estudo</p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Backend Developer Roadmap 2026
          </h1>
          <p className="max-w-2xl text-sm leading-relaxed text-slate-400">
            Seis fases, do aquecimento mental à engenharia com IA. Escolha uma
            trilha e entre no modo foco para o ciclo de 5 etapas.
          </p>
        </div>

        <RoadmapGraph />
      </div>
    </AppShell>
  );
}
