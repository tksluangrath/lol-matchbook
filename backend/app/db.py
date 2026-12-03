"""Postgres + pgvector via pgserver (embedded, pip-installable Postgres)."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings

# Placeholder so imports work; app.main's lifespan swaps in the pgserver engine.
# get_db() reads SessionLocal from this module on each call, so the swap takes effect.
engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
