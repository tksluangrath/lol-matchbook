from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app.main import app

client = TestClient(app)  # no context manager: skips the DB lifespan


def test_foreign_origin_post_is_rejected():
    r = client.post("/refresh", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_allowed_and_missing_origin_pass():
    assert client.get("/health", headers={"Origin": "http://localhost:5173"}).status_code == 200
    assert client.get("/health").status_code == 200


def test_foreign_origin_websocket_is_closed():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/lcu", headers={"Origin": "https://evil.example"}):
            pass


def test_refresh_limit_is_bounded():
    assert client.post("/refresh?limit=100000").status_code == 422
