"""SQLAlchemy models.

`role` is part of matchup identity because a champion can play more than one lane.
"""
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Column, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class MatchupStat(Base):
    """Aggregated win-rate data from the match-data pipeline. `role` is the lane played."""
    __tablename__ = "matchup_stats"

    id = Column(Integer, primary_key=True)
    champ_a = Column(String, nullable=False)
    champ_b = Column(String, nullable=False)
    role = Column(String, nullable=False)
    rank_bracket = Column(String, nullable=False)
    phase = Column(String, nullable=False)  # early | mid | late
    win_rate = Column(Float, nullable=False)
    sample_size = Column(Integer, nullable=False)
    patch = Column(String, nullable=False)

    __table_args__ = (
        UniqueConstraint("champ_a", "champ_b", "role", "rank_bracket", "phase", "patch"),
    )


class Advice(Base):
    """Precomputed advice text from the offline batch job.

    tier: 'eager' (precomputed during /refresh) or 'lazy' (backfilled after a cache miss).
    """
    __tablename__ = "advice"

    id = Column(Integer, primary_key=True)
    champ_a = Column(String, nullable=False)
    champ_b = Column(String, nullable=False)
    role = Column(String, nullable=False)
    rank_bracket = Column(String, nullable=False)
    phase = Column(String, nullable=False)
    text = Column(String, nullable=False)
    fact_source_id = Column(Integer, nullable=True)  # FK to MatchupStat.id
    patch = Column(String, nullable=False)
    is_abstention = Column(Integer, default=0)  # 1 = not enough data to advise
    tier = Column(String, nullable=False)
    generated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("champ_a", "champ_b", "role", "rank_bracket", "phase", "patch"),
        CheckConstraint("tier IN ('eager', 'lazy')", name="ck_advice_tier"),
    )


class BackfillQueue(Base):
    """Lazy-tier cache misses, drained later by a background job (never generated live)."""
    __tablename__ = "backfill_queue"

    id = Column(Integer, primary_key=True)
    champ_a = Column(String, nullable=False)
    champ_b = Column(String, nullable=False)
    rank_bracket = Column(String, nullable=False)
    phase = Column(String, nullable=False)
    requested_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    status = Column(String, nullable=False, default="pending")


class Report(Base):
    """User report from the /report command. Champ fields are optional for general bug reports."""
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True)
    category = Column(String, nullable=False)  # 'bug' | 'matchup_mistake'
    message = Column(String, nullable=False)
    champ_a = Column(String, nullable=True)
    champ_b = Column(String, nullable=True)
    role = Column(String, nullable=True)
    rank_bracket = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        CheckConstraint("category IN ('bug', 'matchup_mistake')", name="ck_report_category"),
    )
