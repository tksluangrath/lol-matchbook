"""Entrypoint for the dev/CI Docker image only (the desktop app starts pgserver itself).

Starts pgserver in this process, seeds an empty database, and runs uvicorn in the
same process so pgserver stays alive for the container's lifetime.
"""
import os
import subprocess

from app.db_migrate import migrate

PGDATA = os.environ.get("PGDATA", "/app/.pgdata")

server, engine = migrate(PGDATA)
os.environ["DATABASE_URL"] = server.get_uri()

from sqlalchemy import text  # noqa: E402

# Seed precomputed data when the DB is empty (free-tier hosts have no persistent disk).
SEED_DATA_PATH = os.path.join(os.path.dirname(__file__), "app", "data_pipeline", "seed_data.sql")
with engine.connect() as conn:
    advice_count = conn.execute(text("SELECT count(*) FROM advice")).scalar()
if advice_count == 0 and os.path.exists(SEED_DATA_PATH):
    import pgserver

    psql = os.path.join(os.path.dirname(pgserver.__file__), "pginstall", "bin", "psql")
    subprocess.run([psql, server.get_uri(), "-f", SEED_DATA_PATH], check=True)

import uvicorn  # noqa: E402

from app.main import app  # noqa: E402 -- import after DATABASE_URL is set, so app.config picks it up

# 0.0.0.0 so docker-compose's port mapping can reach it. The desktop app still binds to localhost.
uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("BACKEND_PORT", 8000)))
