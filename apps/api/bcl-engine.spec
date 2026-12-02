# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

SPEC_DIR = Path(SPECPATH).resolve()
SEEDS_DIR = SPEC_DIR / "app" / "seeds"
TEMPLATES_DIR = SPEC_DIR / "app" / "templates" / "resumo"

crypto_datas, crypto_binaries, crypto_hiddenimports = collect_all("cryptography")

datas = [
    (str(SEEDS_DIR / "*.json"), "app/seeds"),
    (str(TEMPLATES_DIR / "*"), "app/templates/resumo"),
] + crypto_datas
for pkg in ("fastapi", "pydantic", "pydantic_settings", "uvicorn", "sqlalchemy", "aiosqlite", "mcp", "httpx", "email_validator", "cryptography"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

hiddenimports = [
    "aiosqlite",
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.aiosqlite",
    "bcrypt",
    "jwt",
    "multipart",
    "python_multipart",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "email_validator",
    "mcp.server.mcpserver",
    "cryptography",
    "cryptography.x509",
] + crypto_hiddenimports
hiddenimports += collect_submodules("app")

a = Analysis(
    [str(SPEC_DIR / "desktop_entry.py")],
    pathex=[str(SPEC_DIR)],
    binaries=crypto_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "alembic",
        "mcp.cli",
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="bcl-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="bcl-engine",
)
