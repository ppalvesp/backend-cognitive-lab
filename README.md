# Backend Cognitive Lab — Aplicativo Nativo Windows (Roadmap 2026)

Aplicativo desktop nativo do Windows (**Tauri v2 + Rust + WebView2**) para aprendizagem ativa de engenharia Backend fundamentada no **Backend Developer Roadmap (2026)** e em evidências empíricas da ciência cognitiva (*Pretesting Effect*, *Worked/Faded Examples*, *Autoexplicação Cega*, **FSRS v5**, *Prática Intercalada* e *Calibração Metacognitiva*).

## Como Instalar e Usar no Windows (Zero Docker / Zero Terminal)

1. Baixe o instalador mais recente em [GitHub Releases](https://github.com/ppalvesp/backend-cognitive-lab/releases/latest) (ou gere localmente em `dist-installer\Backend Cognitive Lab_<versao>_x64-setup.exe`).
2. Siga o assistente em Português (instalação por usuário, com atalhos na Área de Trabalho e no Menu Iniciar).
3. Ao abrir o **Backend Cognitive Lab**:
   - O banco de dados embarcado **SQLite (modo WAL)** é criado e populado automaticamente em `%LOCALAPPDATA%\BackendCognitiveLab\data\backend_lab.db`;
   - As preferências de usuário (priorizar Ollama local, minimizar para a bandeja, backup/restauração `.bclbackup` e verificação de atualizações) ficam em **Perfil e nível** (`/profile`);
   - As opções técnicas (**OpenRouter API**, **URL/modelo do Ollama**, **Abrir Ollama** e o **instalador 1-clique do Ollama + `qwen3:8b` + `bge-m3`**) ficam na aba discreta de **Ferramentas do Desenvolvedor (`>_`)** no canto inferior esquerdo (`/dev`), gravadas em `%LOCALAPPDATA%\BackendCognitiveLab\config.json`.

## Atualizações Automáticas via GitHub Actions (Autorização em 2 Etapas)

O repositório conta com o workflow [`.github/workflows/release-windows.yml`](.github/workflows/release-windows.yml):
1. **Gatilhos:** todo `push` na branch `main` (gera SemVer `major.minor.<run_number>`) ou tag explícita `v*.*.*` (ex.: `v0.3.6`). Commits que acompanham uma tag podem incluir `[release-tag]` na mensagem para evitar build duplicado na `main`.
2. **Build & Smoke Test em Nuvem (`windows-latest`):**
   - Compila o sidecar Python (`bcl-engine.exe` via PyInstaller `--onedir`) e executa um **smoke test real em `/health`** antes de empacotar;
   - Exporta o frontend Next.js estático 100% offline (`apps/web/out`) e gera os ícones/arte NSIS;
   - Compila o shell Tauri v2 (Rust), assina o instalador NSIS com **Ed25519** (`TAURI_SIGNING_PRIVATE_KEY` + `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`) e publica o instalador + `latest.json` no GitHub Releases.
3. **Atualização Segura no App (2 Etapas):** o aplicativo verifica `latest.json` no GitHub Releases e exige **dupla autorização explícita do usuário**:
   - **Etapa 1:** Autorizar o download do pacote assinado;
   - **Etapa 2:** Autorizar o encerramento seguro do motor local (`bcl-engine.exe`), aplicação do update (mantendo `backend_lab.db` e `config.json` intactos) e reinicialização.

## Gerar um Novo Instalador Windows (`.exe`) a partir do Código-Fonte

```powershell
npm.cmd run dist:win
```
O comando acima compila automaticamente o motor Python standalone (`bcl-engine.exe`), exporta os assets estáticos 100% offline (fontes + Monaco Editor), compila o shell nativo em Rust (`src-tauri`) e copia o instalador final para `dist-installer\`.

## Comandos de Verificação e Testes

```powershell
# Backend (28 testes automatizados sobre SQLite embarcado — sem Docker)
cd apps/api
.\.venv\Scripts\pytest.exe

# Frontend (TypeScript + ESLint + Exportação Estática Offline)
cd apps/web
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```
