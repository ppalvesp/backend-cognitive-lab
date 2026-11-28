# Arquitetura Técnica — Backend Cognitive Lab (Aplicativo Nativo Windows)

## 1. Visão Geral da Arquitetura Desktop Autocontida

O sistema opera como um **aplicativo nativo real do Windows** sem depender de servidores web em `localhost:3000`, Docker Desktop ou arquivos `.env` manuais:

| Camada | Caminho | Tecnologia | Papel em Produção |
| :--- | :--- | :--- | :--- |
| **Shell Nativo Windows** | `/src-tauri` | **Tauri v2 (Rust)** + WebView2 Nativo + Windows Job Object | Janela nativa frameless escura, System Tray, trava de instância única, diálogos nativos e supervisão do motor local |
| **Interface Offline** | `/apps/web` (`out/`) | Next.js Static Export, TypeScript, Tailwind CSS v4, Monaco & Fontes Locais | Embutida diretamente no binário `.exe` compilado, zero requisições a CDNs externos |
| **Motor Cognitivo Sidecar** | `/apps/api` (`bcl-engine.exe`) | FastAPI, SQLAlchemy 2.0 Async, FSRS v5, RAG Híbrido, PyInstaller (`--onedir`) | Processo headless (`CREATE_NO_WINDOW`) em porta loopback efêmera autenticado via `X-BCL-Desktop-Token` |
| **Banco & Preferências** | `%LOCALAPPDATA%\BackendCognitiveLab` | **SQLite 3 (`WAL`)** + `PortableVector` + `config.json` | Auto-criado e populado no primeiro boot; backups portáveis `.bclbackup` validados com SHA-256 |
| **Instalador Windows** | `/dist-installer` | **NSIS (`PortugueseBR`)** via `tauri-bundler` | Setup `.exe` com escolha de diretório, atalhos no Menu Iniciar/Desktop e desinstalador registrado no Windows |

## 2. Garantias de Engenharia de Sistema no Windows

1. **Zero Processos Órfãos (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` + Watchdog PID):** O binário Rust associa `bcl-engine.exe` a um *Job Object* do kernel do Windows e o próprio sidecar monitora o handle do processo pai via `WaitForSingleObject`, garantindo encerramento instantâneo até em finalizações forçadas.
2. **Isolamento IPC Loopback:** A cada inicialização, o shell aloca uma porta efêmera livre em `127.0.0.1` e um token criptográfico de 48 caracteres hexadecimais (`X-BCL-Desktop-Token`), impedindo acessos não autorizados de páginas externas do navegador.
3. **Portabilidade Dialética SQL (`SQLite` + `PostgreSQL`):** `PortableJSON`, `UTCDateTime` e `PortableVector` permitem que toda a suíte de 26 testes automatizados e o aplicativo desktop rodem sobre SQLite `WAL` com busca vetorial em `< 1 ms`, mantendo compatibilidade opcional com PostgreSQL/`pgvector`.
