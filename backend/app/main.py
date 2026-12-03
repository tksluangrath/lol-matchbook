"""FastAPI entrypoint. Run locally with: uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import sessionmaker

import app.db as db
from app.config import settings
from app.db_migrate import migrate
from app.routers import advice, ask, lcu, refresh, report


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Point app.db at pgserver; get_db() reads SessionLocal per call, so this applies to all routers.
    server, engine = migrate()
    db.engine = engine
    db.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    yield
    engine.dispose()
    server.cleanup()


app = FastAPI(title="lol-matchbook backend", lifespan=lifespan)

# Local Vite dev server, the Tauri desktop webview, and the deployed Render static site.
ALLOWED_ORIGINS = {
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "https://lol-matchup-copilot.onrender.com",
}


class RejectForeignOrigin:
    """Refuse browser requests and WebSockets from other sites.

    CORS only hides the response; it does not stop a page from sending a POST or
    opening a WebSocket to the local backend. Requests without an Origin header
    (curl, scripts) are allowed.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            origin = dict(scope["headers"]).get(b"origin", b"").decode()
            if origin and origin not in ALLOWED_ORIGINS:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await send({"type": "http.response.start", "status": 403, "headers": []})
                    await send({"type": "http.response.body", "body": b"origin not allowed"})
                return
        await self.app(scope, receive, send)


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RejectForeignOrigin)

app.include_router(advice.router)
app.include_router(ask.router)
app.include_router(refresh.router)
app.include_router(lcu.router)
app.include_router(report.router)


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.backend_host, port=settings.backend_port)
