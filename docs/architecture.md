# Arquitetura Técnica — Plataforma de Estudo Ativo para Backend (2026)

## 1. Visão Geral do Monorepo

O repositório adota uma arquitetura de monorepo enxuta e desacoplada entre API assíncrona de estudo/cognição (`/apps/api`) e cliente Web responsivo/PWA (`/apps/web`), apoiados por PostgreSQL 16 + `pgvector` via Docker Compose.

| Camada | Caminho | Stack Principal | Porta Padrão |
| :--- | :--- | :--- | :--- |
| **Banco de Dados & Vetores** | `docker-compose.yml` | PostgreSQL 16 (`pgvector/pgvector:pg16`) | `5432` |
| **API & Motor Cognitivo** | `/apps/api` | FastAPI, Python 3.12, SQLAlchemy 2.0 Async, Alembic, Pydantic v2 | `8000` |
| **Aplicação Desktop + Mobile** | `/apps/web` | Next.js (App Router), TypeScript estrito, Tailwind CSS, PWA Manifest | `3000` |

## 2. Separação Ergonômica por Dispositivo

- **Desktop (`1440x900` — Sessões Profundas de 30–60 min):** Navegação visual do grafo do Backend Roadmap 2026, *Worked Examples* comentados, *Faded Examples* em editor de código estruturado, *Blind Summary* e *Debug Challenges*.
- **Mobile (`390x844` — Micro-sessões de 3–10 min):** Pré-testes rápidos, fila diária intercalada (*Interleaving*) agendada via **FSRS**, calibração metacognitiva de confiança (`low` | `medium` | `high`) e instalação via PWA.

## 3. Decisões Técnicas do Milestone 0

1. **Conexão Assíncrona Real (`asyncpg` + SQLAlchemy 2.0):** Nenhuma rota utiliza mocks estáticos; o endpoint `GET /health` consulta diretamente o PostgreSQL e inspeciona `pg_extension` para confirmar a presença da extensão `vector`.
2. **Convenção Determinística de Constraints:** `Base.metadata` define `naming_convention` explícito (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`) para garantir migrações Alembic previsíveis e reversíveis a partir do Milestone 1.
3. **Migração Inicial (`0001_enable_pgvector`):** Habilita `CREATE EXTENSION IF NOT EXISTS vector` de forma idempotente via Alembic, preparando o banco para embeddings semânticos de `science_refs`.
4. **Manifesto PWA Nativo:** Gerado tipadamente em `apps/web/src/app/manifest.ts` (`/manifest.webmanifest`) com ícones dedicados `192x192` e `512x512` para suporte à instalação no celular e desktop.
