# MASTER_PLAN.md — Plataforma de Estudo Ativo para Backend (Desktop + Mobile)

## 0. Diretrizes de Execução para o Harness (Antigravity)

Você atuará como **Principal Software Engineer & Learning Systems Architect**. Sua missão é projetar, construir, testar e verificar uma aplicação completa (Desktop + Mobile via Web Responsiva/PWA) para ensino de desenvolvimento Backend baseada no **Backend Developer Roadmap (2026)** e em **evidências da ciência cognitiva**.

### Guia de Orquestração (Modelo e Nível de Esforço por Etapa)
> **Nota para o operador (usuário):** Alterne o modelo e o esforço no Antigravity conforme a tabela abaixo ao iniciar cada marco. O agente deve pausar e reportar a verificação ao final de cada Milestone para permitir essa troca.

| Etapa / Milestone | Modelo Recomendado | Nível de Esforço | Foco Principal |
| :--- | :--- | :--- | :--- |
| **Milestone 0** (Setup, Monorepo e Infra) | **Gemini Carbon** | **Alto (High)** | Fundação sem erros de dependência, Docker e migrações. |
| **Milestone 1** (Backend Core, Auth e Seeds) | **Gemini Carbon** | **Médio (Medium)** | Implementação direta de schemas, JWT e seeds. |
| **Milestone 2** (Motor FSRS, Interleaving e IA) | **Gemini Carbon** | **Alto (High)** | Lógica algorítmica (FSRS) e Structured Outputs (OpenRouter). |
| **Milestone 3** (Frontend Desktop + Mobile) | **Gemini Neon** *(ou Carbon)* | **Médio (Medium)** | Iteração rápida em React, React Flow, Tailwind e responsividade. |
| **Milestone 4** (PWA, Offline e Dashboard) | **Gemini Neon** *(ou Carbon)* | **Médio (Medium)** | Service Worker, cache local e gráficos de retenção. |

### Regras Obrigatórias de Operação no Antigravity
1. **Fluxo Plan → Execute → Verify:** Antes de escrever código de qualquer marco (Milestone), gere/atualize o plano de implementação e a lista de tarefas (`task.md` / `implementation_plan.md`). Não tente construir todos os marcos de uma vez.
2. **Qualidade e Verificação Real:** Nenhum marco é considerado concluído sem:
   - Testes automatizados passando (Backend com `pytest`, Frontend com build limpo `npm run build` e tipagem TypeScript sem erros).
   - Verificação visual e funcional no navegador (testando viewport Desktop `1440x900` e Mobile `390x844`).
3. **Sem Código Simulado em Produção:** Não deixe `TODO` críticos ou mocks estáticos onde o marco exige persistência real em banco ou lógica funcional (ex.: o algoritmo FSRS e o fluxo de 5 etapas devem funcionar de ponta a ponta).
4. **Arquitetura Limpa:** Mantenha o projeto em um **Monorepo** organizado (`/apps/web` e `/apps/api`) com `docker-compose.yml` para subir PostgreSQL (`pgvector`) e serviços auxiliares com um único comando.

---

## 1. Visão do Produto e Base Científica

O aplicativo **não é** um leitor passivo de artigos nem um clone de IDE para celular. Ele divide a experiência conforme o dispositivo, mantendo sincronização total:

- **Mobile (Micro-sessões de 3–10 min):** Foco em retenção e aquecimento — pré-testes relâmpago, fila diária de revisão espaçada intercalada (FSRS), flashcards de diagnóstico de bug e autoexplicação rápida (texto/voz).
- **Desktop (Sessões profundas de 30–60 min):** Foco em construção e transferência — visualização do grafo do roadmap, *Worked Examples* anotados, *Faded Examples* (completar código parcial no Monaco Editor), exercícios práticos e debugging.

### Mecânicas Obrigatórias Baseadas em Artigos Científicos
Cada feature do sistema implementa um princípio validado empiricamente:
1. **Pré-teste (*Pretesting Effect* — Richland, Kornell & Kao, 2009):** Portão de desbloqueio cognitivo. O usuário *precisa* tentar responder 2–3 perguntas conceituais antes de liberar a teoria do nó. A resposta inicial fica salva para comparação posterior.
2. **Carga Cognitiva (*Worked → Faded Examples* — Sweller, 1988):** Progressão em 3 estágios por conceito: (1) exemplo completo comentado linha a linha; (2) código com 30–50% omitido para preenchimento; (3) desafio prático/debug.
3. **Autoexplicação e Interrogação Elaborativa (Chi et al., 1994):** Tela de "Resumo Cego" (teoria ocultada com blur). O usuário explica o conceito com suas próprias palavras respondendo a um *"por quê?"*. A camada de IA avalia contra uma rubrica JSON e aponta apenas lacunas conceituais.
4. **Prática de Recuperação + Repetição Espaçada (Roediger & Karpicke, 2006; Cepeda et al., 2006):** Motor **FSRS (Free Spaced Repetition Scheduler)** calculando `stability`, `difficulty` e `due_date` por unidade de aprendizagem.
5. **Prática Intercalada (*Interleaving* — Rohrer & Taylor, 2007):** A fila diária de revisão mistura automaticamente tópicos de nós diferentes (ex.: HTTP + SQL + Auth) em vez de blocos repetitivos do mesmo assunto.
6. **Calibração Metacognitiva:** Antes de revelar o gabarito, o usuário seleciona sua confiança (`low` | `medium` | `high`). Errar com confiança `high` dispara alerta de *ilusão de competência* e aumenta a prioridade de revisão.

---

## 2. Conteúdo Base: Backend Developer Roadmap (2026)

O grafo do roadmap deve ser estruturado em 5 fases com pré-requisitos explícitos (`prerequisites[]`) e flag `is_core`:

- **Fase 1 (Base da Web e Ferramentas):** Como a internet funciona, HTTP/HTTPS, DNS, Hospedagem, Noções de Frontend (HTML/CSS/JS), Linguagem Principal (ex.: Python), Git e GitHub.
- **Fase 2 (Dados, APIs e Segurança — Núcleo Empregável):** PostgreSQL, Modelagem/Normalização, Transações/ACID, Índices, Problema N+1, ORMs, APIs REST, OpenAPI, Autenticação (JWT, OAuth, Cookies), Hashing (bcrypt/scrypt), CORS e OWASP Top 10.
- **Fase 3 (Qualidade e Produção):** Testes (Unitários, Integração, Funcionais), Caching (Redis), NoSQL (MongoDB/Redis), Docker, CI/CD, Servidores Web (Nginx/Caddy) e Observabilidade básica.
- **Fase 4 (Arquitetura e Escala):** Monolito vs. Microsserviços, Twelve-Factor Apps, Message Brokers (RabbitMQ/Kafka), WebSockets/SSE, Replicação, Sharding, Teorema CAP, Circuit Breaker, Throttling e Graceful Degradation.
- **Fase 5 (IA no Desenvolvimento Backend):** Fundamentos de LLMs, Structured Outputs, Function Calling, Streaming, Embeddings/Vetores, RAG, Agentes e MCP.

### Base Científica Embutida (`science_refs`)
Criar um seed inicial com resumos estruturados dos artigos-chave (Dunlosky et al. 2013; Roediger & Karpicke 2006; Richland et al. 2009; Sweller 1988; Chi et al. 1994; Cepeda et al. 2006; Rohrer & Taylor 2007) para exibir dicas contextuais de metacognição na UI e embasar os prompts do tutor IA.

---

## 3. Arquitetura Técnica (Monorepo)

```text
/
├── docker-compose.yml          # PostgreSQL (pgvector/pgvector:pg16)
├── apps/
│   ├── api/                    # FastAPI (Python 3.12+), SQLAlchemy 2.0 (async), Alembic, Pydantic v2
│   │   ├── app/
│   │   │   ├── core/           # config, security (JWT/bcrypt), database
│   │   │   ├── models/         # SQLAlchemy models
│   │   │   ├── schemas/        # Pydantic schemas
│   │   │   ├── services/       # fsrs_engine.py, interleaving.py, ai_grader.py
│   │   │   ├── routers/        # auth, roadmap, study_cycle, review_queue, science
│   │   │   └── seeds/          # roadmap_seed.json, science_refs_seed.json
│   │   └── tests/              # pytest + httpx AsyncClient
│   └── web/                    # Next.js (App Router, TypeScript), Tailwind CSS, PWA
│       ├── src/
│       │   ├── app/            # rotas (dashboard, roadmap, study/[slug], review, profile)
│       │   ├── components/
│       │   │   ├── roadmap/    # Grafo interativo com React Flow
│       │   │   ├── study/      # PretestGate, WorkedExample, FadedEditor (Monaco), BlindSummary
│       │   │   └── review/     # Mobile-first InterleavedCard + ConfidenceMeter
│       │   └── lib/            # API client, offline cache (IndexedDB/TanStack Query)
└── docs/                       # Documentação arquitetural e decisões técnicas
```

---

## 4. Modelo de Dados (PostgreSQL + pgvector)

Implementar via SQLAlchemy + Alembic:
1. `users`: `id`, `email`, `password_hash`, `name`, `created_at`.
2. `roadmap_nodes`: `id`, `slug`, `title`, `phase` (1..5), `description`, `prerequisites` (JSONB), `is_core` (bool), `position_x`, `position_y`.
3. `learning_units`: `id`, `node_id` (FK), `unit_type` (`pretest` | `worked_example` | `faded_example` | `blind_summary` | `debug_challenge`), `order_index`, `content_json` (JSONB), `rubric_json` (JSONB).
4. `user_card_states`: `id`, `user_id` (FK), `unit_id` (FK), `stability` (float), `difficulty` (float), `due_date` (timestamp), `lapses` (int), `state` (`new` | `learning` | `review` | `relearning`), `last_reviewed_at`.
5. `attempt_logs`: `id`, `user_id` (FK), `unit_id` (FK), `user_answer` (JSONB), `confidence_level` (`low` | `medium` | `high`), `is_correct` (bool), `score` (float), `ai_feedback` (JSONB), `device_type` (`desktop` | `mobile`), `created_at`.
6. `science_refs`: `id`, `authors`, `year`, `title`, `principle_tag`, `summary`, `ui_tip`, `embedding` (`vector(768)` ou `vector(1536)` opcional/nullable até configurar chave de API).

---

## 5. Plano de Execução em Marcos (Milestones)

Execute um marco por vez. Só avance após concluir os critérios de verificação do marco atual e aguardar confirmação para a próxima etapa.

### Milestone 0 — Setup do Monorepo e Infraestrutura
- **Configuração sugerida:** `Gemini Carbon` | Esforço: `Alto (High)`
- Criar estrutura `/apps/api`, `/apps/web` e `docker-compose.yml` com PostgreSQL + `pgvector`.
- Configurar FastAPI, Alembic, pytest, Next.js (TypeScript + Tailwind), `.gitignore` (incluindo `.env`) e manifesto PWA básico.
- **Verificação:** `docker compose up -d`, migração inicial rodando sem erros, `/health` da API retornando `200 OK` e frontend carregando em `localhost:3000`.

### Milestone 1 — Backend Core, Seeds e Autenticação
- **Configuração sugerida:** `Gemini Carbon` | Esforço: `Médio (Medium)`
- Criar todas as tabelas do modelo de dados e migrações Alembic.
- Implementar autenticação JWT + hashing seguro (`bcrypt`/`argon2`).
- Popular o banco com o seed completo dos nós do Roadmap (Fases 1 a 5) e conteúdo prático detalhado (todas as 5 etapas) para os 3 primeiros nós da Fase 1 (`internet-basics`, `http-https`, `dns-and-hosting`) + `science_refs`.
- **Verificação:** Suite `pytest` cobrindo auth, listagem do grafo do roadmap e retorno das unidades de estudo.

### Milestone 2 — Motor Científico (FSRS, Interleaving e Calibração)
- **Configuração sugerida:** `Gemini Carbon` | Esforço: `Alto (High)`
- Implementar o serviço `fsrs_engine.py` (usando a biblioteca `fsrs` em Python ou implementação fiel do algoritmo FSRS v4/v5).
- Implementar o endpoint `/review/queue` que gera sessões **intercaladas** (misturando nós diferentes com cards vencidos) e registra `confidence_level`, detectando *ilusão de competência* (erro + confiança alta).
- Implementar endpoint de avaliação do "Resumo Cego" (`/study/evaluate-summary`) em `ai_grader.py` integrado ao **OpenRouter** (`[https://openrouter.ai/api/v1](https://openrouter.ai/api/v1)`, lendo `OPENROUTER_API_KEY` e `OPENROUTER_MODEL` do `.env`) usando Structured Outputs — com fallback determinístico por palavras-chave da rubrica caso a chave não esteja configurada.
- **Verificação:** Testes unitários validando o cálculo de `due_date` do FSRS, a mistura intercalada de nós e o alerta de calibração metacognitiva.

### Milestone 3 — Frontend Desktop + Mobile (Experiência Completa)
- **Configuração sugerida:** `Gemini Neon` *(ou `Gemini Carbon`)* | Esforço: `Médio (Medium)`
- **Visualização do Roadmap:** Grafo interativo com **React Flow** exibindo fases, dependências e status de domínio por cor.
- **Fluxo de Estudo em 5 Etapas (`/study/[slug]`):**
  1. `PretestGate`: bloqueia a teoria até o usuário responder o pré-teste.
  2. `WorkedExample`: explicação concisa + código/fluxo anotado.
  3. `FadedExample`: editor de código (Monaco no Desktop, textarea otimizada no Mobile) para completar lacunas.
  4. `BlindSummary`: oculta a teoria, recebe o resumo do usuário e exibe feedback estruturado por rubrica + dica científica (`science_refs`).
  5. `DebugChallenge`: cenário de erro real para diagnosticar.
- **Modo Revisão Mobile-First (`/review`):** Interface limpa otimizada para uma mão no celular, com seletor de confiança (`Baixa`, `Média`, `Alta`) antes de revelar a resposta e botões de avaliação FSRS (`Errei`, `Difícil`, `Bom`, `Fácil`).
- **Verificação:** Build de produção (`npm run build`), navegação completa no navegador em modo Desktop (`1440x900`) e Mobile (`390x844`) validando o ciclo completo de um nó e uma sessão de revisão.

### Milestone 4 — PWA, Offline-First e Dashboard de Retenção
- **Configuração sugerida:** `Gemini Neon` *(ou `Gemini Carbon`)* | Esforço: `Médio (Medium)`
- Configurar Service Worker / PWA instalável e cache local (TanStack Query Persist / IndexedDB) para permitir revisões offline no celular com sincronização posterior.
- Criar Dashboard de Retenção mostrando: progresso por fase do roadmap, curva de retenção estimada (cards "esfriando"), índice de calibração de confiança e histórico de estudos.
- **Verificação:** Teste de responsividade, inspeção de manifest/PWA e revisão final de lint/testes em todo o monorepo.

---

## 6. Primeira Ação Imediata

Assim que ler este arquivo:
1. Inspecione o diretório atual do workspace.
2. Gere o `implementation_plan.md` detalhado para o **Milestone 0** e o arquivo de acompanhamento `task.md` com todos os marcos.
3. Inicie imediatamente a execução do **Milestone 0**, reportando o resultado da verificação e aguardando minha confirmação antes de passar para o Milestone 1.