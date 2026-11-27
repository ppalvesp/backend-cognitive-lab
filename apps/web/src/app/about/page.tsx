"use client";

import Link from "next/link";
import {
  ArrowRight,
  BarChart3,
  BookOpenCheck,
  CalendarDays,
  Command,
  FlaskConical,
  Home,
  Info,
  Map as MapIcon,
  Repeat,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";

const TABS_GUIDE = [
  {
    href: "/",
    title: "Início (Cockpit Pessoal)",
    icon: Home,
    desc: "Seu painel diário: mostra o próximo passo no botão 'Continuar de onde parou', sua meta de horas do dia, quantas revisões FSRS venceram hoje e sua sequência de dias ativos.",
  },
  {
    href: "/roadmap",
    title: "Mapa de estudo",
    icon: MapIcon,
    desc: "Visão completa das Fases 0 a 5 em formato de grafo de dependências. Use para enxergar o caminho todo e escolher qualquer módulo já desbloqueado.",
  },
  {
    href: "/study/web-real-life",
    title: "Estudo ativo (Ciclo em 5 Etapas)",
    icon: BookOpenCheck,
    desc: "Onde você aprende conteúdo novo sem sobrecarga: 1) Pré-teste diagnóstico, 2) Exemplo resolvido com glossário lateral, 3) Lacunas inline no código, 4) Resumo cego avaliado por IA e 5) Debug de incidente real.",
  },
  {
    href: "/review",
    title: "Revisão do dia (FSRS v5)",
    icon: Repeat,
    desc: "Sua fila diária de retenção. Mistura tópicos de módulos diferentes (Interleaving) e agenda cada card no momento ideal antes do esquecimento, cruzando sua confiança com seu acerto real.",
  },
  {
    href: "/calendar",
    title: "Calendário",
    icon: CalendarDays,
    desc: "Acompanhe suas sessões registradas pelo Timer manual ou lançadas diretamente, com metas diária, semanal, mensal e anual ajustadas ao seu nível de experiência.",
  },
  {
    href: "/dashboard",
    title: "Dashboard",
    icon: BarChart3,
    desc: "Métricas de retenção ao longo do tempo, estabilidade média de memória no FSRS e alertas de Ilusão de Competência para você calibrar seu estudo.",
  },
  {
    href: "/profile",
    title: "Perfil e nível",
    icon: UserCheck,
    desc: "Alterne entre Partindo do Zero (Fase 0), Iniciante (Fase 1) e Intermediário a qualquer momento, ou redefina todo o progresso local com confirmação anti-clique acidental.",
  },
];

const SCIENCE_PILLARS = [
  {
    name: "Pré-teste Produtivo",
    ref: "Richland et al. (2009)",
    detail:
      "Tentar responder antes de ler a explicação prepara o cérebro para notar exatamente o que importa na teoria logo em seguida.",
  },
  {
    name: "Worked & Faded Examples",
    ref: "Sweller & Cooper (1985)",
    detail:
      "Primeiro você lê código comentado linha a linha; depois preenche apenas lacunas-chave dentro do código antes de escrever tudo sozinho.",
  },
  {
    name: "Evocação Ativa (Resumo Cego)",
    ref: "Roediger & Karpicke (2006)",
    detail:
      "Explicar o conceito de memória sem consultar anotações fortalece muito mais a retenção do que reler material pronto.",
  },
  {
    name: "Espaçamento FSRS v5 + Interleaving",
    ref: "Cepeda et al. (2006) · Rohrer & Taylor (2007)",
    detail:
      "Revisões espaçadas e intercaladas entre assuntos treinam seu cérebro a escolher qual conceito aplicar em problemas reais.",
  },
];

export default function AboutPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6">
        <header className="space-y-2">
          <div className="inline-flex items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-3 py-1 text-xs font-medium text-indigo-200">
            <Info className="h-3.5 w-3.5 text-accent" />
            Sobre o Backend Cognitive Lab
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
            Guia de Uso & Nota do Criador
          </h1>
          <p className="text-sm text-slate-400">
            Entenda como cada aba funciona no seu fluxo diário e a base
            científica por trás da plataforma.
          </p>
        </header>

        {/* Nota do Criador */}
        <section
          data-testid="about-creator-note"
          className="surface-elevated space-y-4 rounded-2xl border border-accent/30 bg-surface p-6 sm:p-7"
        >
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/15 text-accent">
              <FlaskConical className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-base font-bold text-white sm:text-lg">
                Nota do Criador
              </h2>
              <p className="text-xs text-slate-400">
                Por que este laboratório foi construído assim
              </p>
            </div>
          </div>

          <p className="text-sm leading-relaxed text-slate-200">
            Criei este app para{" "}
            <strong className="font-semibold text-white">
              otimizar ao máximo a aprendizagem utilizando dados científicos
              como base para definir os métodos
            </strong>
            . Em vez de seguir o modelo tradicional de assistir aulas passivas e
            reler resumos, cada etapa da plataforma foi desenhada em cima de
            evidências da ciência cognitiva — medindo não só o que você acerta,
            mas também sua calibração de confiança e o intervalo ideal de
            revisão antes do esquecimento.
          </p>

          <div className="grid grid-cols-1 gap-3 pt-1 sm:grid-cols-2">
            {SCIENCE_PILLARS.map((pillar) => (
              <div
                key={pillar.name}
                className="rounded-xl border border-line bg-canvas/70 p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold text-indigo-200">
                    {pillar.name}
                  </h3>
                  <span className="font-mono text-[10px] text-slate-500">
                    {pillar.ref}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                  {pillar.detail}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Como Utilizar o App e suas Abas */}
        <section
          data-testid="about-tabs-guide"
          className="space-y-4 rounded-2xl border border-line bg-surface p-6 sm:p-7"
        >
          <div className="space-y-1">
            <h2 className="text-base font-bold text-white sm:text-lg">
              Como utilizar o app e cada aba
            </h2>
            <p className="text-xs text-slate-400">
              Fluxo recomendado: comece pelo Início, faça sua Revisão do dia e
              avance um módulo no Estudo ativo usando o Timer de foco.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {TABS_GUIDE.map((tab) => {
              const Icon = tab.icon;
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className="group flex flex-col justify-between gap-3 rounded-xl border border-line bg-canvas/60 p-4 transition-colors hover:border-line-strong hover:bg-canvas"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-2 text-sm font-semibold text-slate-100 group-hover:text-white">
                        <Icon className="h-4 w-4 text-accent" />
                        {tab.title}
                      </span>
                      <ArrowRight className="h-3.5 w-3.5 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-accent" />
                    </div>
                    <p className="text-xs leading-relaxed text-slate-400">
                      {tab.desc}
                    </p>
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        {/* Recursos de Ergonomia & Atalhos */}
        <section className="rounded-2xl border border-line bg-surface p-6">
          <h2 className="flex items-center gap-2 text-sm font-bold text-white">
            <Sparkles className="h-4 w-4 text-accent" />
            Recursos rápidos durante o estudo
          </h2>
          <ul className="mt-3 grid grid-cols-1 gap-2.5 text-xs text-slate-300 sm:grid-cols-2">
            <li className="flex items-start gap-2 rounded-xl border border-line bg-canvas/50 p-3">
              <Command className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
              <span>
                <strong className="text-white">Paleta `Ctrl + K`:</strong> pule
                direto para qualquer módulo, mude o tamanho da fonte ou ative o
                Modo Luz Noturna.
              </span>
            </li>
            <li className="flex items-start gap-2 rounded-xl border border-line bg-canvas/50 p-3">
              <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
              <span>
                <strong className="text-white">Tutor IA & Glossário:</strong>{" "}
                passe o mouse ou clique em símbolos do código, ou selecione
                qualquer texto para perguntar à IA.
              </span>
            </li>
          </ul>
        </section>
      </div>
    </AppShell>
  );
}
