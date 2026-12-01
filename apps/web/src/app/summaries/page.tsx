import { AppShell } from "@/components/layout/AppShell";
import { SummariesGeneratorView } from "@/components/summaries/SummariesGeneratorView";

export default function SummariesPage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <div className="space-y-2">
          <p className="text-xs font-medium text-accent">
            API OpenRouter (Rápido · PDF, PPTX, DOCX, PNG/JPG) · Diagramação 2 Passadas
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Gerador de Resumos e Banco de Questões
          </h1>
          <p className="max-w-3xl text-sm leading-relaxed text-slate-400">
            Envie seus slides, capítulos, imagens e provas antigas (PDF, PPTX,
            DOCX, PNG/JPG) para gerar um material de revisão completo com índice
            paginado, tabelas comparativas, mapa de prioridades e questões
            comentadas no padrão da skill.
          </p>
        </div>

        <SummariesGeneratorView />
      </div>
    </AppShell>
  );
}
