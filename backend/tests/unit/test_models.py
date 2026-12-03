"""Model constraints against a real pgserver instance (needs Python <=3.12)."""
import shutil
import tempfile

import pgserver
import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models import Advice, Base, BackfillQueue, MatchupStat


@pytest.fixture(scope="module")
def db_session():
    pgdata = tempfile.mkdtemp(prefix="test_models_pgdata_")
    srv = pgserver.get_server(pgdata, cleanup_mode="stop")
    try:
        # Use the psycopg (v3) driver.
        uri = srv.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
        engine = create_engine(uri)
        Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(bind=engine)
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()
    finally:
        srv.cleanup()
        shutil.rmtree(pgdata, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_tables(db_session):
    """Empty the tables after each test (the server is module-scoped)."""
    yield
    db_session.rollback()
    for model in (MatchupStat, Advice, BackfillQueue):
        db_session.query(model).delete()
    db_session.commit()


def test_matchup_stat_duplicate_key_raises(db_session):
    """A duplicate identity key must be rejected by the DB."""
    row_kwargs = dict(
        champ_a="Darius",
        champ_b="Garen",
        role="TOP",
        rank_bracket="GOLD",
        phase="early",
        win_rate=0.52,
        sample_size=100,
        patch="16.15.1",
    )
    db_session.add(MatchupStat(**row_kwargs))
    db_session.commit()

    db_session.add(MatchupStat(**row_kwargs))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_matchup_stat_same_pair_different_role_is_not_a_duplicate(db_session):
    """The same pair is allowed under different roles (flex picks)."""
    common = dict(
        champ_a="Yone",
        champ_b="Zed",
        rank_bracket="DIAMOND",
        phase="mid",
        win_rate=0.5,
        sample_size=50,
        patch="16.15.1",
    )
    db_session.add(MatchupStat(role="TOP", **common))
    db_session.add(MatchupStat(role="MIDDLE", **common))
    db_session.commit()  # must not raise

    rows = (
        db_session.query(MatchupStat)
        .filter_by(champ_a="Yone", champ_b="Zed")
        .all()
    )
    assert {r.role for r in rows} == {"TOP", "MIDDLE"}


def test_advice_tier_rejects_value_outside_eager_lazy(db_session):
    advice = Advice(
        champ_a="Ashe",
        champ_b="Vayne",
        role="BOTTOM",
        rank_bracket="PLATINUM",
        phase="late",
        text="placeholder",
        patch="16.15.1",
        tier="mediumrare",  # invalid -- only eager|lazy allowed
    )
    db_session.add(advice)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize("valid_tier", ["eager", "lazy"])
def test_advice_tier_accepts_eager_and_lazy(db_session, valid_tier):
    advice = Advice(
        champ_a="Ashe",
        champ_b="Vayne",
        role="BOTTOM",
        rank_bracket="PLATINUM",
        phase="late",
        text="placeholder",
        patch="16.15.1",
        tier=valid_tier,
    )
    db_session.add(advice)
    db_session.commit()  # must not raise

    saved = db_session.query(Advice).filter_by(tier=valid_tier).one()
    assert saved.tier == valid_tier
    assert saved.generated_at is not None


def test_backfill_queue_round_trips_a_row(db_session):
    row = BackfillQueue(
        champ_a="Kayle",
        champ_b="Fiora",
        rank_bracket="IRON",
        phase="early",
        status="pending",
    )
    db_session.add(row)
    db_session.commit()

    saved = (
        db_session.query(BackfillQueue)
        .filter_by(champ_a="Kayle", champ_b="Fiora")
        .one()
    )
    assert saved.champ_a == "Kayle"
    assert saved.champ_b == "Fiora"
    assert saved.rank_bracket == "IRON"
    assert saved.phase == "early"
    assert saved.status == "pending"
    assert saved.requested_at is not None
    assert saved.id is not None
