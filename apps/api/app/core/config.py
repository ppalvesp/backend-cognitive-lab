from functools import lru_cache
import json
import os
from pathlib import Path
import sys
from typing import Annotated, Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

IS_FROZEN = bool(getattr(sys, "frozen", False))
MEIPASS_DIR = Path(getattr(sys, "_MEIPASS", "")) if IS_FROZEN else None

API_DIR = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else Path(__file__).resolve().parents[2]
)
REPO_ROOT = (
    API_DIR
    if IS_FROZEN
    else Path(__file__).resolve().parents[4]
)

DESKTOP_CORS_ORIGINS: tuple[str, ...] = (
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
    "app://bcl",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)

PERSISTED_RUNTIME_KEYS: tuple[str, ...] = (
    "openrouter_api_key",
    "openrouter_model",
    "openrouter_base_url",
    "ollama_base_url",
    "ollama_chat_model",
    "ollama_embed_model",
    "prefer_local_ollama",
    "minimize_to_tray",
)


def is_desktop_mode_enabled() -> bool:
    """Return True when running inside the packaged desktop engine or explicit desktop mode."""
    if IS_FROZEN:
        return True
    raw = os.environ.get("BCL_DESKTOP_MODE", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def get_desktop_appdata_dir() -> Path:
    """Resolve %LOCALAPPDATA%\\BackendCognitiveLab (or BCL_DATA_DIR override) and ensure dirs exist."""
    override = os.environ.get("BCL_DATA_DIR", "").strip()
    if override:
        base = Path(override).expanduser().resolve()
    elif sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        root = (
            Path(local_app_data)
            if local_app_data
            else (Path.home() / "AppData" / "Local")
        )
        base = root / "BackendCognitiveLab"
    else:
        base = Path.home() / ".local" / "share" / "BackendCognitiveLab"

    (base / "data").mkdir(parents=True, exist_ok=True)
    (base / "logs").mkdir(parents=True, exist_ok=True)
    return base


def get_default_sqlite_db_path() -> Path:
    return get_desktop_appdata_dir() / "data" / "backend_lab.db"


def get_default_sqlite_url() -> str:
    return f"sqlite+aiosqlite:///{get_default_sqlite_db_path().as_posix()}"


def get_runtime_config_path() -> Path:
    return get_desktop_appdata_dir() / "config.json"


def get_seeds_dir() -> Path:
    """Locate bundled JSON seeds both in source checkouts and PyInstaller builds."""
    env_res = os.environ.get("APP_RESOURCES_DIR", "").strip()
    if env_res:
        candidate = Path(env_res) / "seeds"
        if candidate.exists():
            return candidate
    if MEIPASS_DIR is not None:
        frozen_seeds = MEIPASS_DIR / "app" / "seeds"
        if frozen_seeds.exists():
            return frozen_seeds
    return Path(__file__).resolve().parents[1] / "seeds"


class Settings(BaseSettings):
    """Centralized application settings supporting Desktop SQLite and Dev environments."""

    model_config = SettingsConfigDict(
        env_file=(
            ()
            if is_desktop_mode_enabled()
            else (str(REPO_ROOT / ".env"), str(API_DIR / ".env"))
        ),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Backend Active Learning API"
    app_env: str = "desktop" if is_desktop_mode_enabled() else "development"
    app_version: str = "0.3.6"
    api_port: int = 8000

    bcl_desktop_mode: bool = is_desktop_mode_enabled()
    desktop_ipc_token: str = os.environ.get("BCL_DESKTOP_TOKEN", "").strip()
    minimize_to_tray: bool = False

    database_url: str = (
        os.environ.get("BCL_DATABASE_URL", "").strip()
        or (
            get_default_sqlite_url()
            if is_desktop_mode_enabled()
            else "postgresql+asyncpg://postgres:postgres@localhost:5432/backend_study"
        )
    )
    cors_origins: Annotated[list[str], NoDecode] = list(DESKTOP_CORS_ORIGINS)

    jwt_secret_key: str = "dev-only-local-jwt-secret-key-backend-roadmap-2026-secure"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    single_user_mode: bool = True
    local_user_email: str = "local@backendlab.dev"
    local_user_name: str = "Estudante Local"

    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-2.5-flash"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "qwen3:8b"
    ollama_summary_model: str = "qwen3:14b"
    ollama_embed_model: str = "bge-m3"
    ollama_timeout_seconds: float = 120.0
    prefer_local_ollama: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        parsed_list: list[str]
        if isinstance(value, list):
            parsed_list = [str(v).strip() for v in value if str(v).strip()]
        else:
            cleaned = value.strip()
            if cleaned.startswith("[") and cleaned.endswith("]"):
                loaded = json.loads(cleaned)
                parsed_list = (
                    [str(item).strip() for item in loaded if str(item).strip()]
                    if isinstance(loaded, list)
                    else []
                )
            else:
                parsed_list = [
                    origin.strip()
                    for origin in cleaned.split(",")
                    if origin.strip()
                ]

        for required_origin in DESKTOP_CORS_ORIGINS:
            if required_origin not in parsed_list:
                parsed_list.append(required_origin)
        return parsed_list


def apply_persisted_runtime_overrides(target: Settings) -> Settings:
    """Overlay user preferences saved in %LOCALAPPDATA%\\BackendCognitiveLab\\config.json."""
    cfg_path = get_runtime_config_path()
    if not cfg_path.exists():
        return target
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return target
        for key in PERSISTED_RUNTIME_KEYS:
            if key in raw and raw[key] is not None:
                setattr(target, key, raw[key])
    except Exception:
        pass
    return target


def save_runtime_overrides(updates: dict[str, Any], target: Settings | None = None) -> Settings:
    """Persist runtime AI/Desktop preferences to config.json and mutate live settings immediately."""
    active = target or settings
    cfg_path = get_runtime_config_path()
    existing: dict[str, Any] = {}
    if cfg_path.exists():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except Exception:
            existing = {}

    for key, val in updates.items():
        if key in PERSISTED_RUNTIME_KEYS and val is not None:
            existing[key] = val
            setattr(active, key, val)

    cfg_path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return active


@lru_cache
def get_settings() -> Settings:
    instance = Settings()
    if instance.bcl_desktop_mode or get_runtime_config_path().exists():
        apply_persisted_runtime_overrides(instance)
    return instance


settings = get_settings()
