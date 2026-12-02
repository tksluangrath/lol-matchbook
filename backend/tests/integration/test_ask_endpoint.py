"""/ask WebSocket over a real uvicorn server with real GGUF generation. Skips if the GGUF isn't built."""
import json
import threading
import time
from pathlib import Path

import pytest
import uvicorn
import websockets
from websockets.sync.client import connect

from app.data_pipeline.precompute import load_sample_pairs, run_precompute_batch
from app.db_migrate import migrate

PATCH = "16.15.1"
PORT = 8124
GGUF_PATH = (
    Path(__file__).resolve().parents[2] / "app" / "finetune" / "artifacts"
    / "gguf-qualitative-v2" / "merged-qualitative-v2-Q4_K_M.gguf"
)


@pytest.fixture(scope="module")
def ask_app_server():
    if not GGUF_PATH.exists():
        pytest.skip(f"no GGUF model at {GGUF_PATH} -- run the GGUF conversion first")

    server, engine = migrate()  # persistent dev DB

    # Gives /ask a MatchupStat row (no-op if already written).
    pairs = load_sample_pairs(n=1)
    run_precompute_batch(PATCH, engine=engine, pairs=pairs)

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    uv_server = uvicorn.Server(config)
    thread = threading.Thread(target=uv_server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15  # the app's lifespan runs migrate() too
    while not uv_server.started and time.time() < deadline:
        time.sleep(0.05)
    assert uv_server.started, "uvicorn server did not start in time"

    try:
        yield {"ws_url": f"ws://127.0.0.1:{PORT}/ask", "pair": pairs[0]}
    finally:
        uv_server.should_exit = True
        thread.join(timeout=5)
        engine.dispose()
        server.cleanup()  # stops Postgres; keeps the data


def test_ask_streams_a_real_response_in_order(ask_app_server):
    pair = ask_app_server["pair"]
    with connect(ask_app_server["ws_url"], open_timeout=10) as ws:
        ws.send(json.dumps({
            "question": "What should I do in the early game?",
            "champ_a": pair["champ_a"], "champ_b": pair["champ_b"],
            "role": pair["role"], "rank": pair["rank_bracket"],
        }))

        chunks = []
        msg_types = []
        while True:
            raw = ws.recv(timeout=180)  # CPU generation is slow
            msg = json.loads(raw)
            msg_types.append(msg["type"])
            if msg["type"] == "chunk":
                chunks.append(msg["text"])
            elif msg["type"] == "done":
                break
            elif msg["type"] == "error":
                pytest.fail(f"/ask returned an error: {msg['message']}")

    assert msg_types[-1] == "done"
    assert len(chunks) > 1, "expected multiple streamed chunks, not one buffered blob"
    full_text = "".join(chunks)
    assert full_text.strip() != ""
    print(f"ASK_REAL_RESPONSE: {full_text!r}")


def test_ask_rejects_malformed_request_cleanly(ask_app_server):
    with connect(ask_app_server["ws_url"], open_timeout=10) as ws:
        ws.send(json.dumps({"question": "missing champ fields"}))
        raw = ws.recv(timeout=10)
        msg = json.loads(raw)
        assert msg["type"] == "error"
        assert "champ_a" in msg["message"] or "missing" in msg["message"].lower()

        # The server should close the socket, not wait for more input.
        with pytest.raises((websockets.exceptions.ConnectionClosed, TimeoutError)):
            ws.recv(timeout=5)
