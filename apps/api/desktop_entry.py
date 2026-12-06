"""
Standalone Windows Sidecar Entrypoint for Backend Cognitive Lab (bcl-engine.exe).

Runs FastAPI + Embedded SQLite WAL without console windows, writing rotating logs to
%LOCALAPPDATA%\\BackendCognitiveLab\\logs\\engine.log and automatically terminating if
the parent Tauri shell exits unexpectedly.
"""

import argparse
import ctypes
import io
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import threading


def _setup_headless_streams_and_logging(log_dir: Path) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "engine.log"

    # Prevent Uvicorn / libraries from crashing when frozen with console=False
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()

    handler = RotatingFileHandler(
        log_file,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    return logging.getLogger("bcl.engine")


def _start_parent_process_watchdog(
    parent_pid: int, logger: logging.Logger
) -> None:
    if parent_pid <= 0 or sys.platform != "win32":
        return

    def _wait_on_parent() -> None:
        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, parent_pid)
        if not handle:
            logger.warning(
                "Parent PID %s no longer accessible; shutting down sidecar.",
                parent_pid,
            )
            os._exit(0)
        try:
            kernel32.WaitForSingleObject(handle, INFINITE)
            logger.info(
                "Parent PID %s exited; terminating bcl-engine cleanly.",
                parent_pid,
            )
        finally:
            kernel32.CloseHandle(handle)
        os._exit(0)

    thread = threading.Thread(
        target=_wait_on_parent, name="bcl-parent-watchdog", daemon=True
    )
    thread.start()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backend Cognitive Lab Engine")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--parent-pid", type=int, default=0)
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--ipc-token", default="")
    parser.add_argument("--sandbox-worker", action="store_true")
    args = parser.parse_args()

    if args.sandbox_worker:
        from app.services.python_sandbox import run_cli_sandbox_worker

        run_cli_sandbox_worker()
        return

    os.environ["BCL_DESKTOP_MODE"] = "1"
    if args.data_dir.strip():
        os.environ["BCL_DATA_DIR"] = args.data_dir.strip()
    if args.ipc_token.strip():
        os.environ["BCL_DESKTOP_TOKEN"] = args.ipc_token.strip()

    from app.core.config import get_desktop_appdata_dir

    app_dir = get_desktop_appdata_dir()
    logger = _setup_headless_streams_and_logging(app_dir / "logs")
    logger.info(
        "Starting Backend Cognitive Lab Engine on %s:%s (data_dir=%s)",
        args.host,
        args.port,
        app_dir,
    )

    if args.parent_pid > 0:
        _start_parent_process_watchdog(args.parent_pid, logger)

    import uvicorn
    from app.main import app

    config = uvicorn.Config(
        app=app,
        host=args.host,
        port=args.port,
        log_config=None,
        access_log=False,
        workers=1,
    )
    server = uvicorn.Server(config)
    server.run()


if __name__ == "__main__":
    main()
