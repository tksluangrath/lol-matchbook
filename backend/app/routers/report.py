"""POST /report: store a bug or matchup-mistake report for a human to triage."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Report

router = APIRouter()


class ReportRequest(BaseModel):
    category: Literal["bug", "matchup_mistake"]
    message: str
    champ_a: str | None = None
    champ_b: str | None = None
    role: str | None = None
    rank: str | None = None


@router.post("/report")
def report(body: ReportRequest, db: Session = Depends(get_db)):
    row = Report(
        category=body.category,
        message=body.message,
        champ_a=body.champ_a,
        champ_b=body.champ_b,
        role=body.role,
        rank_bracket=body.rank,
    )
    db.add(row)
    db.commit()
    return {"status": "received"}
