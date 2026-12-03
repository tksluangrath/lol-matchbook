"""POST /refresh: user-triggered precompute pass (rank pairs, fetch context, generate, write).

Runs as a background task because a pass can take far longer than a request timeout.
Progress goes to the server log.
"""
import logging

from fastapi import APIRouter, BackgroundTasks, Query

import app.db as db
from app.data_pipeline.precompute import build_pair_with_context, rank_real_candidate_pairs, run_precompute_batch

router = APIRouter()
logger = logging.getLogger("refresh")

PATCH = "16.15.1"
# Bounded batches; call again to continue (already-written pairs are skipped).
DEFAULT_LIMIT = 50

_refresh_running = False  # single-process app, so a module flag is enough


def _run_refresh(limit: int):
    global _refresh_running
    try:
        logger.info("refresh: ranking candidate pairs")
        ranked = rank_real_candidate_pairs()
        targets = ranked[:limit]
        logger.info("refresh: building context for %d candidates", len(targets))
        pairs = [build_pair_with_context(r) for r in targets]
        logger.info("refresh: running precompute batch")
        result = run_precompute_batch(PATCH, engine=db.engine, pairs=pairs)
        logger.info(
            "refresh: done written=%d skipped=%d already_present=%d",
            len(result["written_pairs"]), len(result["skipped"]), len(result["already_present"]),
        )
    except Exception:
        logger.exception("refresh: failed")
    finally:
        _refresh_running = False


@router.post("/refresh")
def refresh(background_tasks: BackgroundTasks, limit: int = Query(DEFAULT_LIMIT, ge=1, le=200)):
    """Start a precompute pass over the top `limit` pairs in the background; no-op if one is running."""
    global _refresh_running
    if _refresh_running:
        return {"status": "already_running"}
    _refresh_running = True
    background_tasks.add_task(_run_refresh, limit)
    return {"status": "started", "limit": limit}
