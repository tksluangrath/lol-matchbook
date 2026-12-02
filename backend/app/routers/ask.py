"""/ask WebSocket: live follow-up chat (retrieval + local quantized model). Seconds of latency is fine.

`role` is required, same as GET /advice, since a champion can play more than one lane.
"""
import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import app.db as db
from app.finetune.qualitative_advice import fact_grounding_check
from app.llm.context import build_ask_context
from app.llm.serve import stream_tokens

router = APIRouter()

REQUIRED_FIELDS = ("question", "champ_a", "champ_b", "role", "rank")


@router.websocket("/ask")
async def ask(websocket: WebSocket):
    await websocket.accept()
    try:
        payload = await websocket.receive_json()
    except (WebSocketDisconnect, ValueError):
        return

    missing = [f for f in REQUIRED_FIELDS if not payload.get(f)]
    if missing:
        await websocket.send_json({"type": "error", "message": f"missing required field(s): {', '.join(missing)}"})
        await websocket.close()
        return

    session = db.SessionLocal()
    try:
        try:
            # Blocking DB + HTTP I/O, so run it off the event loop.
            ask_context = await asyncio.to_thread(
                build_ask_context,
                session,
                payload["champ_a"],
                payload["champ_b"],
                payload["role"],
                payload["rank"],
                payload["question"],
            )
        except Exception as exc:
            await websocket.send_json({"type": "error", "message": f"could not build context: {exc}"})
            await websocket.close()
            return

        full_response = []
        try:
            async for chunk in stream_tokens(ask_context.prompt):
                full_response.append(chunk)
                await websocket.send_json({"type": "chunk", "text": chunk})
        except WebSocketDisconnect:
            return
        except Exception as exc:
            await websocket.send_json({"type": "error", "message": f"generation failed: {exc}"})
            await websocket.close()
            return

        # Same grounding check precompute uses. The text already streamed, so warn instead of regenerating.
        grounding = fact_grounding_check("".join(full_response), ask_context.grounding_source, ask_context.win_rate_pct)
        if not grounding["passed"]:
            await websocket.send_json({
                "type": "warning",
                "message": (
                    "This answer may contain an unverified claim: "
                    f"{', '.join(grounding['invented_phrases'] + [f'{p}%' for p in grounding['mismatched_percentages']])}."
                ),
            })

        await websocket.send_json({"type": "done"})
        await websocket.close()
    finally:
        session.close()
