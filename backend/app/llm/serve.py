"""CPU-only generation for /ask via llama-cpp-python and the Q4_K_M GGUF.

Never uses the GPU: /ask runs while the game is open and needs it.
"""
from __future__ import annotations

import asyncio
import functools
from pathlib import Path
from typing import AsyncIterator, Iterator

from app.finetune.prompts import SYSTEM_PROMPT

GGUF_PATH = (
    Path(__file__).resolve().parents[1] / "finetune" / "artifacts"
    / "gguf-qualitative-v2" / "merged-qualitative-v2-Q4_K_M.gguf"
)
MAX_TOKENS = 400


@functools.lru_cache(maxsize=1)
def _load_model():
    """Load the model once per process (~2-3s)."""
    from llama_cpp import Llama

    if not GGUF_PATH.exists():
        raise FileNotFoundError(
            f"No GGUF model at {GGUF_PATH} -- run the GGUF conversion first."
        )
    return Llama(model_path=str(GGUF_PATH), n_ctx=4096, n_threads=8, n_gpu_layers=0, verbose=False)


def _generate_sync(prompt: str) -> Iterator[str]:
    """Blocking greedy generation, yielding text as it's produced."""
    llm = _load_model()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    for chunk in llm.create_chat_completion(messages=messages, max_tokens=MAX_TOKENS, temperature=0.0, stream=True):
        delta = chunk["choices"][0]["delta"]
        text = delta.get("content")
        if text:
            yield text


async def stream_tokens(prompt: str) -> AsyncIterator[str]:
    """Run generation in a worker thread and stream chunks back through a queue."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[str | Exception | None] = asyncio.Queue()

    def produce() -> None:
        try:
            for chunk in _generate_sync(prompt):
                loop.call_soon_threadsafe(queue.put_nowait, chunk)
        except Exception as exc:  # re-raised on the async side
            loop.call_soon_threadsafe(queue.put_nowait, exc)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    loop.run_in_executor(None, produce)
    while True:
        item = await queue.get()
        if item is None:
            return
        if isinstance(item, Exception):
            raise item
        yield item
