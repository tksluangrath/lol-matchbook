"""GET /advice: the champ-select path. DB lookup only, no model call (target <200ms).

On a miss, falls back to a wider rank bracket, then to Data Dragon champion blurbs.
"""
import functools

import requests
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Advice, BackfillQueue

router = APIRouter()

REQUIRED_PHASES = ("early", "mid", "late")

DDRAGON_CHAMPION_URL = "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion/{champ}.json"
FALLBACK_PATCH = "16.15.1"  # patch used by the finetune data


@functools.lru_cache(maxsize=256)
def _champion_archetype_blurb(champ_key: str, patch: str = FALLBACK_PATCH) -> str:
    """Data Dragon lore blurb. A cold-cache network fetch can exceed the 200ms target."""
    resp = requests.get(DDRAGON_CHAMPION_URL.format(patch=patch, champ=champ_key), timeout=15)
    resp.raise_for_status()
    return resp.json()["data"][champ_key]["blurb"]


def _log_backfill_miss(db: Session, champ_a: str, champ_b: str, rank: str) -> None:
    """One backfill row per miss. phase="early" is a placeholder: generation covers all phases at once."""
    db.add(BackfillQueue(champ_a=champ_a, champ_b=champ_b, rank_bracket=rank, phase="early", status="pending"))
    db.commit()


def _lookup(db: Session, champ_a: str, champ_b: str, role: str, rank: str) -> dict | None:
    """Exact (champ_a, champ_b, role, rank) lookup at the most recent patch
    with any row for this matchup, or None if nothing is precomputed."""
    # max() compares patch strings lexicographically ("16.9.1" > "16.15.1").
    # Fine while all rows share one patch; needs a real version compare once they don't.
    latest_patch = db.execute(
        select(func.max(Advice.patch)).where(
            Advice.champ_a == champ_a, Advice.champ_b == champ_b,
            Advice.role == role, Advice.rank_bracket == rank,
        )
    ).scalar()
    if latest_patch is None:
        return None

    rows = db.execute(
        select(Advice).where(
            Advice.champ_a == champ_a, Advice.champ_b == champ_b, Advice.role == role,
            Advice.rank_bracket == rank, Advice.patch == latest_patch,
        )
    ).scalars().all()

    row_by_phase = {r.phase: r for r in rows}
    if any(r.is_abstention for r in rows):
        return {"status": "abstention", "reason": "not enough data at this rank"}
    if not all(phase in row_by_phase for phase in REQUIRED_PHASES):
        return None
    return {phase: row_by_phase[phase].text for phase in REQUIRED_PHASES}


@router.get("/advice")
def get_advice(
    champ_a: str = Query(...),
    champ_b: str = Query(...),
    role: str = Query(...),
    rank: str = Query(...),
    db: Session = Depends(get_db),
):
    """`role` is required because a champion can play more than one lane."""
    exact = _lookup(db, champ_a, champ_b, role, rank)
    if exact is not None:
        return exact

    # Fallback 1: any rank bracket we do have (all precomputed rows are "emerald").
    _log_backfill_miss(db, champ_a, champ_b, rank)

    any_rank_row = db.execute(
        select(Advice.rank_bracket)
        .where(Advice.champ_a == champ_a, Advice.champ_b == champ_b, Advice.role == role)
        .limit(1)
    ).first()
    if any_rank_row is not None:
        wider = _lookup(db, champ_a, champ_b, role, any_rank_row[0])
        if wider is not None:
            if "status" in wider:  # abstention beats a generic blurb
                return wider
            return {**wider, "source": "wider_rank_fallback"}

    # Fallback 2: generic champion blurbs.
    try:
        blurb_a = _champion_archetype_blurb(champ_a)
        blurb_b = _champion_archetype_blurb(champ_b)
    except requests.RequestException:
        return JSONResponse(status_code=404, content={"status": "not_precomputed"})

    return {
        "status": "archetype_fallback", "source": "archetype_fallback",
        "champ_a_blurb": blurb_a, "champ_b_blurb": blurb_b,
    }
