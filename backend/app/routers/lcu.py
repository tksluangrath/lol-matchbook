"""/lcu WebSocket: pushes live champ-select state to the frontend.

Sends {"type": "idle"} when there's nothing to show, so the UI can tell idle from not-yet-connected.
One listener per connection: the app serves a single local player.
"""

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.lcu.listener import LCUListener

router = APIRouter()


@router.websocket("/lcu")
async def lcu(websocket: WebSocket):
    await websocket.accept()
    listener = LCUListener()
    try:
        async for state in listener.poll_session():
            if state is None:
                await websocket.send_json({"type": "idle"})
            else:
                await websocket.send_json({"type": "champ_select", **state})
    except (WebSocketDisconnect, asyncio.CancelledError):
        return
