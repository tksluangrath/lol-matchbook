"""Builds the prompt for the live /ask path.

Includes precomputed advice for the matchup and asks for the same win-condition-first style the
adapter was trained on; without both, answers read like a kit tooltip dump.
"""
from __future__ import annotations

from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finetune.qualitative_advice import ability_whitelist_block, fetch_champion_detail
from app.models import Advice, MatchupStat
from app.retrieval.index import champion_text

NO_DATA_NOTE = "No observed match data yet for this matchup at this rank."

# With no stats, any cited percentage is ungrounded; this value can never match one.
NO_STAT_SENTINEL_PCT = -1000.0


class AskContext(NamedTuple):
    prompt: str
    grounding_source: str
    win_rate_pct: float


def _lookup_stat(db: Session, champ_a: str, champ_b: str, role: str, rank: str) -> MatchupStat | None:
    """Latest-patch stat row for this matchup. Any phase works: all phases share the same numbers."""
    latest_patch = db.execute(
        select(func.max(MatchupStat.patch)).where(
            MatchupStat.champ_a == champ_a, MatchupStat.champ_b == champ_b,
            MatchupStat.role == role, MatchupStat.rank_bracket == rank,
        )
    ).scalar()
    if latest_patch is None:
        return None
    return db.execute(
        select(MatchupStat).where(
            MatchupStat.champ_a == champ_a, MatchupStat.champ_b == champ_b,
            MatchupStat.role == role, MatchupStat.rank_bracket == rank,
            MatchupStat.patch == latest_patch,
        ).order_by(MatchupStat.phase).limit(1)
    ).scalars().first()


def _stats_block(db: Session, champ_a: str, champ_b: str, role: str, rank: str) -> tuple[str, float]:
    """Stats sentence and win rate for grounding, falling back to any rank bracket like /advice does."""
    stat = _lookup_stat(db, champ_a, champ_b, role, rank)
    if stat is None:
        wider_rank_row = db.execute(
            select(MatchupStat.rank_bracket)
            .where(MatchupStat.champ_a == champ_a, MatchupStat.champ_b == champ_b, MatchupStat.role == role)
            .limit(1)
        ).first()
        if wider_rank_row is not None:
            stat = _lookup_stat(db, champ_a, champ_b, role, wider_rank_row[0])

    if stat is None:
        return NO_DATA_NOTE, NO_STAT_SENTINEL_PCT

    game_word = "game" if stat.sample_size == 1 else "games"
    win_rate_pct = round(stat.win_rate * 100)
    return (
        f"Context: {stat.sample_size} {game_word} observed this patch between "
        f"{champ_a} and {champ_b} in the {role} lane. {champ_a} win rate: {win_rate_pct}%."
    ), float(win_rate_pct)


def _lookup_precomputed_advice(db: Session, champ_a: str, champ_b: str, role: str, rank: str) -> dict[str, str] | None:
    """Precomputed {phase: text} for this pair (any rank as fallback), or None if missing or abstained."""

    def _rows_at(rank_bracket: str) -> dict[str, str] | None:
        latest_patch = db.execute(
            select(func.max(Advice.patch)).where(
                Advice.champ_a == champ_a, Advice.champ_b == champ_b,
                Advice.role == role, Advice.rank_bracket == rank_bracket,
            )
        ).scalar()
        if latest_patch is None:
            return None
        rows = db.execute(
            select(Advice).where(
                Advice.champ_a == champ_a, Advice.champ_b == champ_b, Advice.role == role,
                Advice.rank_bracket == rank_bracket, Advice.patch == latest_patch,
            )
        ).scalars().all()
        if not rows or any(r.is_abstention for r in rows):
            return None
        by_phase = {r.phase: r.text for r in rows if r.text}
        return by_phase or None

    found = _rows_at(rank)
    if found is not None:
        return found

    wider_rank_row = db.execute(
        select(Advice.rank_bracket)
        .where(Advice.champ_a == champ_a, Advice.champ_b == champ_b, Advice.role == role)
        .limit(1)
    ).first()
    if wider_rank_row is not None:
        return _rows_at(wider_rank_row[0])
    return None


def _precomputed_notes_block(precomputed: dict[str, str] | None) -> str:
    if not precomputed:
        return ""
    lines = ["Precomputed strategic notes for this matchup (already written, real, and fact-checked):"]
    for phase in ("early", "mid", "late"):
        if phase in precomputed:
            lines.append(f"{phase.capitalize()}: {precomputed[phase]}")
    return "\n".join(lines) + "\n"


def build_ask_context(db: Session, champ_a: str, champ_b: str, role: str, rank: str, question: str) -> AskContext:
    """Build the /ask prompt plus the facts the caller needs for the grounding check."""
    stats_block, win_rate_pct = _stats_block(db, champ_a, champ_b, role, rank)
    precomputed = _lookup_precomputed_advice(db, champ_a, champ_b, role, rank)
    notes_block = _precomputed_notes_block(precomputed)

    champ_a_detail = fetch_champion_detail(champ_a)
    champ_b_detail = fetch_champion_detail(champ_b)
    champ_a_kit = f"{champ_a} kit: {champion_text(champ_a_detail)}"
    champ_b_kit = f"{champ_b} kit: {champion_text(champ_b_detail)}"
    whitelist = ability_whitelist_block(champ_a, champ_a_detail, champ_b, champ_b_detail)

    grounding_source = f"{notes_block}{champ_a_kit}\n{champ_b_kit}\n{whitelist}"

    prompt = (
        f"{stats_block}\n{notes_block}{champ_a_kit}\n{champ_b_kit}\n{whitelist}\n"
        "Instruction: Using only the facts and precomputed notes given "
        "above, answer the user's question below. Start with a one- or "
        "two-sentence win condition: who should win this matchup if both "
        "play correctly, and the specific reason why. Then explain the key "
        "levers that decide it -- do not restate ability descriptions one "
        "by one; use them only to support your reasoning. Directly answer "
        "the question asked. Do not cite any ability, item, or statistic "
        "that is not stated above.\n"
        f"Question: {question}"
    )

    return AskContext(prompt=prompt, grounding_source=grounding_source, win_rate_pct=win_rate_pct)
