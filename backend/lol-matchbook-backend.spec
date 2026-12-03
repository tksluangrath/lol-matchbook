# PyInstaller spec for the desktop app's backend sidecar. Run it from backend/:
#   cd backend && pyinstaller lol-matchbook-backend.spec
# Bundles app/main.py's uvicorn.run() entry point into one executable.
#
# pgserver's Postgres binaries are package data, not imports, so they are
# listed explicitly or the bundled app can't start Postgres.
import pgserver
import os

pgserver_dir = os.path.dirname(pgserver.__file__)

block_cipher = None

a = Analysis(
    ["app/main.py"],
    pathex=["."],
    binaries=[],
    datas=[
        (os.path.join(pgserver_dir, "pginstall"), "pgserver/pginstall"),
    ],
    hiddenimports=[
        "app.routers.advice",
        "app.routers.ask",
        "app.routers.refresh",
        "app.routers.lcu",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="lol-matchbook-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
