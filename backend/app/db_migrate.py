"""Start the embedded pgserver Postgres and create all tables from app.models.Base.

pgserver ships wheels only for Python 3.9-3.12, so run this under <=3.12.
"""
from __future__ import annotations

import os
import sys

import pgserver
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.models import Base


def _default_pgdata() -> str:
    # A frozen (PyInstaller) build unpacks to a new temp dir each launch, so
    # pgdata must live in a stable per-user location instead.
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            # Known gap: a username with a space hits the same pgserver bug as macOS below.
            base = os.environ.get("APPDATA", os.path.expanduser("~"))
            return os.path.join(base, "lol-matchbook", "pgdata")
        # Not ~/Library/Application Support: pgserver splits the socket dir on
        # whitespace, so a path with a space breaks Postgres startup.
        return os.path.join(os.path.expanduser("~"), ".lol-matchbook", "pgdata")
    return os.path.join(os.path.dirname(__file__), "..", "..", ".pgdata")


# PGDATA is set in the Dockerfile: the repo-relative default resolves outside
# /app in the container, where the non-root user can't write.
DEFAULT_PGDATA = os.environ.get("PGDATA") or _default_pgdata()


def migrate(pgdata: str = DEFAULT_PGDATA) -> tuple["pgserver.PostgresServer", Engine]:
    """Start pgserver at `pgdata` and create any missing tables (idempotent).

    The caller owns `server.cleanup()` and `engine.dispose()`.
    """
    os.makedirs(pgdata, exist_ok=True)
    srv = pgserver.get_server(pgdata, cleanup_mode="stop")
    engine = create_engine(srv.get_uri())
    Base.metadata.create_all(engine)
    return srv, engine


if __name__ == "__main__":
    server, eng = migrate()
    try:
        print(f"Migrated tables at {server.get_uri()}")
        print("Tables:", sorted(Base.metadata.tables.keys()))
    finally:
        eng.dispose()
        server.cleanup()
