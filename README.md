# Backend Cognitive Lab — Plataforma de Estudo Ativo (Roadmap 2026)

Aplicação completa (Desktop + Mobile PWA Offline-First) para aprendizagem ativa de engenharia Backend fundamentada no **Backend Developer Roadmap (2026)** e em evidências empíricas da ciência cognitiva (Pretesting Effect, Worked/Faded Examples, Autoexplicação Cega, FSRS v5, Prática Intercalada e Calibração Metacognitiva).

## Como Rodar Localmente (após religar o computador)

### 1. Subir PostgreSQL 16 + `pgvector`
```powershell
docker compose up -d
```

### 2. Subir Backend FastAPI (`/apps/api` — porta `8000`)
```powershell
cd apps/api
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seeds.seed_runner
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 3. Subir Frontend Next.js PWA (`/apps/web` — porta `3000`)
```powershell
cd apps/web
npm.cmd run dev
```
Acesse `http://localhost:3000` (Web/PWA) e `http://localhost:8000/docs` (OpenAPI).

## Comandos de Verificação e Testes
```powershell
# Backend (17 testes automatizados)
cd apps/api
.\.venv\Scripts\pytest.exe

# Frontend (TypeScript + ESLint + Build de Produção)
cd apps/web
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```
