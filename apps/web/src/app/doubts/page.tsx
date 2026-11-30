import { AppShell } from "@/components/layout/AppShell";
import { DoubtsView } from "@/components/doubts/DoubtsView";

export default function DoubtsPage() {
  return (
    <AppShell>
      <div className="space-y-8">
        <div className="space-y-2">
          <p className="text-xs font-medium text-accent">
            Mapeamento Cognitivo de Fraquezas
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
            Dúvidas e pontos de atenção
          </h1>
          <p className="max-w-3xl text-sm leading-relaxed text-slate-400">
            Tudo o que você erra ou pergunta durante as atividades fica salvo
            aqui com a Fase, Subfase, Exercício e Conceito exatos — pronto para
            você pesquisar melhor depois, destravar com o Tutor IA ou explorar
            com um professor na vida real.
          </p>
        </div>

        <DoubtsView />
      </div>
    </AppShell>
  );
}
