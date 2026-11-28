# Backend Cognitive Lab — Aplicativo Nativo Windows (Roadmap 2026)

Aplicativo desktop nativo do Windows (**Tauri v2 + Rust + WebView2**) para aprendizagem ativa de engenharia Backend fundamentada no **Backend Developer Roadmap (2026)** e em evidências empíricas da ciência cognitiva (*Pretesting Effect*, *Worked/Faded Examples*, *Autoexplicação Cega*, **FSRS v5**, *Prática Intercalada* e *Calibração Metacognitiva*).

## Como Instalar e Usar no Windows (Zero Docker / Zero Terminal)

1. Execute o instalador padronizado gerado em:
   ```text
   dist-installer\Backend Cognitive Lab_0.2.0_x64-setup.exe
   ```
2. Siga o assistente em Português (escolha entre instalação para o usuário atual ou todos os usuários, com atalhos na Área de Trabalho e no Menu Iniciar).
3. Ao abrir o **Backend Cognitive Lab**:
   - O banco de dados embarcado **SQLite (modo WAL)** é criado e populado automaticamente em `%LOCALAPPDATA%\BackendCognitiveLab\data\backend_lab.db`;
   - As chaves de IA (`OpenRouter`) e a conexão com modelos locais (`Ollama`) são configuradas diretamente dentro do app em **Perfil → Aplicativo Windows, IA & Dados Locais** (`%LOCALAPPDATA%\BackendCognitiveLab\config.json`), com exportação/restauração nativa de backups `.bclbackup`.

## Atualizações Automáticas via Branch `main` (Autorização em 2 Etapas)

O repositório conta com o workflow [`.github/workflows/release-windows.yml`](.github/workflows/release-windows.yml):
1. Todo `push` na branch `main` dispara o build em nuvem (`windows-latest`), gera uma versão SemVer monotônica (`0.2.<run_number>`), assina o instalador com **Ed25519** (`TAURI_SIGNING_PRIVATE_KEY`) e publica o `latest.json` no GitHub Releases.
2. O aplicativo instalado verifica silenciosamente se há versão nova e exige **dupla autorização explícita do usuário**:
   - **Etapa 1:** Autorizar o download do pacote assinado;
   - **Etapa 2:** Autorizar o fechamento seguro do motor local (`bcl-engine.exe`), aplicação do update e reinicialização.

## Gerar um Novo Instalador Windows (`.exe`) a partir do Código-Fonte

```powershell
npm.cmd run dist:win
```
O comando acima compila automaticamente o motor Python standalone (`bcl-engine.exe`), exporta os assets estáticos 100% offline (fontes + Monaco Editor), compila o shell nativo em Rust (`src-tauri`) e copia o instalador final para `dist-installer\`.

## Comandos de Verificação e Testes

```powershell
# Backend (26 testes automatizados sobre SQLite embarcado — sem Docker)
cd apps/api
.\.venv\Scripts\pytest.exe

# Frontend (TypeScript + ESLint + Exportação Estática Offline)
cd apps/web
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```
