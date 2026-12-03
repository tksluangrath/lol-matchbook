"""force_regenerate_pairs must touch only the named targets, and never delete rows when the new generation fails.

Uses a temp pgserver DB with the model monkeypatched out.
"""
import shutil
import tempfile

import pytest
from sqlalchemy import select

from app.data_pipeline import precompute
from app.data_pipeline.precompute import force_regenerate_pairs
from app.db_migrate import migrate
from app.models import Advice, MatchupStat

PATCH = "16.15.1"

TARGET = {
    "champ_a": "Caitlyn", "champ_b": "Samira", "role": "bottom",
    "rank_bracket": "emerald", "sample_size": 5, "win_rate": 0.4,
    "generation_prompt": "Context: 5 games observed this patch between Caitlyn and Samira in the bottom lane. Caitlyn win rate: 40%.\nCaitlyn kit: real kit text\nSamira kit: real kit text",
}
BYSTANDER = {
    "champ_a": "Briar", "champ_b": "Viego", "role": "jungle",
    "rank_bracket": "emerald", "sample_size": 3, "win_rate": 0.5,
    "generation_prompt": "Context: 3 games observed this patch between Briar and Viego in the jungle lane. Briar win rate: 50%.\nBriar kit: real kit text\nSamira kit: real kit text",
}


def _fake_generate(model, tokenizer, prompt, max_new_tokens, **kw):
    # No invented capitalized phrases, no cited percentage -- passes
    # fact_grounding_check unconditionally.
    return "Early:\nplay safe.\n\nMid:\nregenerated content.\n\nLate:\nclose it out."


@pytest.fixture
def db():
    pgdata = tempfile.mkdtemp(prefix="force_regen_test_")
    server, engine = migrate(pgdata=pgdata)
    try:
        yield engine
    finally:
        engine.dispose()
        server.cleanup()
        shutil.rmtree(pgdata, ignore_errors=True)


def _seed_written(engine, pair, patch):
    """Write a pair through the real precompute path."""
    precompute.run_precompute_batch(patch, engine=engine, pairs=[pair])


def test_force_regenerate_touches_only_named_target_not_bystander(monkeypatch, db):
    monkeypatch.setattr("app.finetune.eval.generate", _fake_generate)
    monkeypatch.setattr("app.finetune.eval.load_model_and_tokenizer", lambda adapter_dir: ("fake-model", "fake-tok"))

    _seed_written(db, TARGET, PATCH)
    _seed_written(db, BYSTANDER, PATCH)

    with db.connect() as conn:
        bystander_before = conn.execute(
            select(Advice).where(Advice.champ_a == "Briar", Advice.champ_b == "Viego", Advice.role == "jungle")
        ).fetchall()
        bystander_stats_before = conn.execute(
            select(MatchupStat).where(MatchupStat.champ_a == "Briar", MatchupStat.champ_b == "Viego", MatchupStat.role == "jungle")
        ).fetchall()
    assert len(bystander_before) == 3  # early/mid/late

    result = force_regenerate_pairs(
        PATCH, targets=[("Caitlyn", "Samira", "bottom")], engine=db, pairs=[TARGET],
    )

    assert result["written_pairs"] == [{"champ_a": "Caitlyn", "champ_b": "Samira", "role": "bottom"}]

    with db.connect() as conn:
        bystander_after = conn.execute(
            select(Advice).where(Advice.champ_a == "Briar", Advice.champ_b == "Viego", Advice.role == "jungle")
        ).fetchall()
        bystander_stats_after = conn.execute(
            select(MatchupStat).where(MatchupStat.champ_a == "Briar", MatchupStat.champ_b == "Viego", MatchupStat.role == "jungle")
        ).fetchall()
        target_rows = conn.execute(
            select(Advice).where(Advice.champ_a == "Caitlyn", Advice.champ_b == "Samira", Advice.role == "bottom")
        ).fetchall()

    # Bystander untouched.
    assert {r.id for r in bystander_after} == {r.id for r in bystander_before}
    assert sorted(r.text for r in bystander_after) == sorted(r.text for r in bystander_before)
    assert {s.id for s in bystander_stats_after} == {s.id for s in bystander_stats_before}

    # Target regenerated.
    assert len(target_rows) == 3
    for row in target_rows:
        assert row.text in {"play safe.", "regenerated content.", "close it out."}


def test_force_regenerate_never_deletes_a_pair_not_named_in_targets(monkeypatch, db):
    # BYSTANDER is in `pairs` but not `targets`, so it must not be regenerated.
    monkeypatch.setattr("app.finetune.eval.generate", _fake_generate)
    monkeypatch.setattr("app.finetune.eval.load_model_and_tokenizer", lambda adapter_dir: ("fake-model", "fake-tok"))

    _seed_written(db, BYSTANDER, PATCH)
    with db.connect() as conn:
        before = conn.execute(select(Advice)).fetchall()
    assert len(before) == 3

    result = force_regenerate_pairs(
        PATCH, targets=[("Caitlyn", "Samira", "bottom")], engine=db, pairs=[TARGET, BYSTANDER],
    )

    assert result["written_pairs"] == [{"champ_a": "Caitlyn", "champ_b": "Samira", "role": "bottom"}]

    with db.connect() as conn:
        after = conn.execute(select(Advice).where(Advice.champ_a == "Briar")).fetchall()
    assert len(after) == 3
    assert {r.id for r in after} == {r.id for r in before}


def _fake_generate_hallucinated(model, tokenizer, prompt, max_new_tokens, **kw):
    # No "Late:" label, so section splitting fails.
    return "Early:\nfoo.\n\nMid:\nbar."


def test_force_regenerate_leaves_targets_own_row_untouched_on_failed_check(monkeypatch, db):
    # Rows used to be deleted before the check, losing the only copy on failure.
    monkeypatch.setattr("app.finetune.eval.generate", _fake_generate)
    monkeypatch.setattr("app.finetune.eval.load_model_and_tokenizer", lambda adapter_dir: ("fake-model", "fake-tok"))
    _seed_written(db, TARGET, PATCH)

    monkeypatch.setattr("app.finetune.eval.generate", _fake_generate_hallucinated)
    result = force_regenerate_pairs(
        PATCH, targets=[("Caitlyn", "Samira", "bottom")], engine=db, pairs=[TARGET],
    )

    assert result["written_pairs"] == []
    assert result["skipped"][0]["reason"] == "could_not_split_sections"

    with db.connect() as conn:
        rows = conn.execute(
            select(Advice).where(Advice.champ_a == "Caitlyn", Advice.champ_b == "Samira", Advice.role == "bottom")
        ).fetchall()
    assert len(rows) == 3
    assert {r.text for r in rows} == {"play safe.", "regenerated content.", "close it out."}
