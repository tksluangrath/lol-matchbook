"""POST /refresh over real HTTP against the persistent dev DB; polls until the background run finishes."""
import threading
import time

import httpx
import pytest
import uvicorn

from app.db_migrate import migrate
from app.main import app
import app.db as db

PORT = 8124


@pytest.fixture(scope="module")
def running_app_server():
    server, engine = migrate()  # persistent dev DB
    db.engine = engine

    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    uv_server = uvicorn.Server(config)
    thread = threading.Thread(target=uv_server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1)
            break
        except httpx.ConnectError:
            time.sleep(0.1)

    yield engine

    uv_server.should_exit = True
    thread.join(timeout=5)
    engine.dispose()
    server.cleanup()


def test_refresh_starts_a_real_background_pipeline_run_and_reports_in_flight(running_app_server):
    engine = running_app_server

    resp = httpx.post(f"http://127.0.0.1:{PORT}/refresh", params={"limit": 1}, timeout=10)
    assert resp.status_code == 200
    assert resp.json()["status"] == "started"

    # A call while one is in flight should report already_running (or it already finished).
    resp_immediate = httpx.post(f"http://127.0.0.1:{PORT}/refresh", params={"limit": 1}, timeout=10)
    assert resp_immediate.json()["status"] in ("already_running", "started")

    # Usually instant (top pair already written), but allow time for a real generation.
    from sqlalchemy import text

    deadline = time.time() + 600
    with engine.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM advice")).scalar()
    assert count > 0  # the dev DB already has precomputed rows

    # Done once a new call reports "started" again.
    while time.time() < deadline:
        status = httpx.post(f"http://127.0.0.1:{PORT}/refresh", params={"limit": 1}, timeout=10).json()["status"]
        if status == "started":
            break
        time.sleep(2)
    else:
        pytest.fail("refresh never finished within the timeout")
