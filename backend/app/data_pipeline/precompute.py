"""Offline batch job: generate early/mid/late advice with the dedicated qualitative adapter
and write MatchupStat + Advice rows.

Win rate and sample size go into the prompt as a context sentence; the model restates them.
The source data isn't phase-sliced, so each pair's single stat is written to all three phase rows.
Writes use INSERT ... ON CONFLICT DO NOTHING, so reruns are safe.
"""
import json
import re
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app.data_pipeline.aggregate import aggregate_matchup_stats, filter_valid_matches
from app.data_pipeline.riot_client import load_hf_csv_matches
from app.finetune.qualitative_advice import (
    ability_whitelist_block,
    champion_text,
    fact_grounding_check,
    fetch_champion_detail,
)
from app.models import Advice, MatchupStat

DATA_DIR = Path(__file__).resolve().parents[1] / "finetune" / "data"
QUAL_HELDOUT_PATH = DATA_DIR / "qualitative_advice_heldout.jsonl"
HELDOUT_CONTEXT_PATH = DATA_DIR / "heldout_context.jsonl"
DEFAULT_ADAPTER_DIR = (
    Path(__file__).resolve().parents[1] / "finetune" / "artifacts" / "smoke-adapter-qualitative-dedicated-v2"
)
MAX_NEW_TOKENS = 400

# Locally cached HF dataset CSV.
DEFAULT_MATCH_CSV = (
    "/Users/terrance/.cache/huggingface/hub/datasets--BoostedJonP--league_of_legends_match_data/"
    "snapshots/00aa8cff89383127ff6a2d7d26a6b01fcef80c04/league_of_legends_emerald_match_data.csv"
)

CONTEXT_RE = re.compile(r"Context: (\d+) games? observed this patch between .+ win rate: (\d+)%")

# The model also writes "Mid-game:", "Late game:", etc.; exact matching would drop real sections.
EARLY_RE = re.compile(r"\bEarly\s*game:|\bEarly:", re.IGNORECASE)
MID_RE = re.compile(r"\bMid[-\s]*game:|\bMid:", re.IGNORECASE)
LATE_RE = re.compile(r"\bLate\s*game:|\bLate:", re.IGNORECASE)


def load_sample_pairs(n: int = 10) -> list[dict]:
    """First n held-out pairs, with rank and stats parsed from heldout_context.jsonl."""
    qual_rows = [json.loads(l) for l in QUAL_HELDOUT_PATH.read_text(encoding="utf-8").splitlines() if l.strip()][:n]
    ctx_rows = {
        (r["champ_a"], r["champ_b"], r["role"]): r
        for r in (json.loads(l) for l in HELDOUT_CONTEXT_PATH.read_text(encoding="utf-8").splitlines() if l.strip())
    }

    pairs = []
    for row in qual_rows:
        key = (row["champ_a"], row["champ_b"], row["role"])
        ctx_row = ctx_rows[key]
        m = CONTEXT_RE.search(ctx_row["prompt"])
        if not m:
            raise ValueError(f"could not parse sample_size/win_rate from {key}'s context: {ctx_row['prompt']!r}")
        sample_size, win_rate_pct = int(m.group(1)), int(m.group(2))
        pairs.append({
            "champ_a": row["champ_a"], "champ_b": row["champ_b"], "role": row["role"],
            "rank_bracket": ctx_row["rank"], "sample_size": sample_size,
            "win_rate": win_rate_pct / 100, "generation_prompt": row["context"],
        })
    return pairs


def rank_real_candidate_pairs(csv_path: str = DEFAULT_MATCH_CSV) -> list[dict]:
    """Every matchup with observed games, most-played first."""
    matches = load_hf_csv_matches(csv_path)
    valid = filter_valid_matches(matches)
    rows = aggregate_matchup_stats(valid)
    rows.sort(key=lambda r: r["sample_size"], reverse=True)
    return rows


def build_pair_with_context(stat_row: dict) -> dict:
    """Build a run_precompute_batch pair from a stats row. Makes 2 Data Dragon requests."""
    champ_a_detail = fetch_champion_detail(stat_row["champ_a"])
    champ_b_detail = fetch_champion_detail(stat_row["champ_b"])
    game_word = "game" if stat_row["sample_size"] == 1 else "games"
    win_rate_pct = round(stat_row["win_rate"] * 100)
    context_block = (
        f"Context: {stat_row['sample_size']} {game_word} observed this patch between "
        f"{stat_row['champ_a']} and {stat_row['champ_b']} in the {stat_row['role']} lane. "
        f"{stat_row['champ_a']} win rate: {win_rate_pct}%."
    )
    champ_a_kit = f"{stat_row['champ_a']} kit: {champion_text(champ_a_detail)}"
    champ_b_kit = f"{stat_row['champ_b']} kit: {champion_text(champ_b_detail)}"
    whitelist = ability_whitelist_block(stat_row["champ_a"], champ_a_detail, stat_row["champ_b"], champ_b_detail)
    return {
        "champ_a": stat_row["champ_a"], "champ_b": stat_row["champ_b"], "role": stat_row["role"],
        "rank_bracket": stat_row["rank"], "sample_size": stat_row["sample_size"],
        "win_rate": stat_row["win_rate"],
        "generation_prompt": f"{context_block}\n{champ_a_kit}\n{champ_b_kit}\n{whitelist}",
    }


def split_into_sections(text: str) -> dict[str, str] | None:
    """Split generated text into {"early", "mid", "late"}, or None if any label is missing."""
    found = []
    for phase, regex in (("early", EARLY_RE), ("mid", MID_RE), ("late", LATE_RE)):
        m = regex.search(text)
        if m:
            found.append((m.start(), m.end(), phase))
    if len(found) != 3:
        return None
    found.sort()
    sections = {}
    for i, (start, end, phase) in enumerate(found):
        content_end = found[i + 1][0] if i + 1 < len(found) else len(text)
        sections[phase] = text[end:content_end].strip()
    return sections


def _advice_already_written(session: Session, pair: dict, patch: str) -> bool:
    existing = session.execute(
        select(Advice.id).where(
            Advice.champ_a == pair["champ_a"], Advice.champ_b == pair["champ_b"],
            Advice.role == pair["role"], Advice.rank_bracket == pair["rank_bracket"],
            Advice.patch == patch,
        )
    ).first()
    return existing is not None


def _generate_and_check_pair(pair: dict, model, tokenizer, max_new_tokens: int, **gen_kwargs) -> dict:
    """Generate for one pair and run the grounding and section checks. No DB access."""
    from app.finetune.eval import generate  # lazy: keeps the training stack out of the serving image

    output = generate(model, tokenizer, pair["generation_prompt"], max_new_tokens, **gen_kwargs)
    expected_pct = round(pair["win_rate"] * 100)
    grounding = fact_grounding_check(output, pair["generation_prompt"], expected_pct)
    sections = split_into_sections(output)

    if sections is None or not grounding["passed"]:
        return {
            "passed": False,
            "champ_a": pair["champ_a"], "champ_b": pair["champ_b"], "role": pair["role"],
            "reason": "could_not_split_sections" if sections is None else "grounding_failed",
            "invented_phrases": grounding["invented_phrases"],
            "model_output": output,
        }
    return {"passed": True, "sections": sections}


# Greedy decoding repeats the same failure, so retries sample with mild, untuned settings.
SAMPLING_GEN_KWARGS = {"do_sample": True, "temperature": 0.7, "top_p": 0.9}
MAX_SAMPLING_RETRIES = 2  # extra attempts after the initial greedy one


def _generate_and_check_pair_with_sampling_retry(pair: dict, model, tokenizer, max_new_tokens: int) -> dict:
    """Greedy attempt, then up to MAX_SAMPLING_RETRIES sampled ones. Returns the first pass or the last failure."""
    check = _generate_and_check_pair(pair, model, tokenizer, max_new_tokens)
    if check["passed"]:
        return check
    for _ in range(MAX_SAMPLING_RETRIES):
        check = _generate_and_check_pair(pair, model, tokenizer, max_new_tokens, **SAMPLING_GEN_KWARGS)
        if check["passed"]:
            return check
    return check


def _write_pair_sections(session: Session, pair: dict, patch: str, sections: dict[str, str]) -> dict:
    """Write MatchupStat + Advice rows for a pair whose sections already passed the checks."""
    phase_to_stat_id = {}
    for phase in ("early", "mid", "late"):
        stmt = insert(MatchupStat).values(
            champ_a=pair["champ_a"], champ_b=pair["champ_b"], role=pair["role"],
            rank_bracket=pair["rank_bracket"], phase=phase,
            win_rate=pair["win_rate"], sample_size=pair["sample_size"], patch=patch,
        ).on_conflict_do_nothing(
            index_elements=["champ_a", "champ_b", "role", "rank_bracket", "phase", "patch"]
        ).returning(MatchupStat.id)
        result = session.execute(stmt).first()
        if result is None:
            result = session.execute(
                select(MatchupStat.id).where(
                    MatchupStat.champ_a == pair["champ_a"], MatchupStat.champ_b == pair["champ_b"],
                    MatchupStat.role == pair["role"], MatchupStat.rank_bracket == pair["rank_bracket"],
                    MatchupStat.phase == phase, MatchupStat.patch == patch,
                )
            ).first()
        phase_to_stat_id[phase] = result[0]

    for phase in ("early", "mid", "late"):
        session.execute(
            insert(Advice).values(
                champ_a=pair["champ_a"], champ_b=pair["champ_b"], role=pair["role"],
                rank_bracket=pair["rank_bracket"], phase=phase, text=sections[phase],
                fact_source_id=phase_to_stat_id[phase], patch=patch,
                is_abstention=0, tier="eager",
            ).on_conflict_do_nothing(
                index_elements=["champ_a", "champ_b", "role", "rank_bracket", "phase", "patch"]
            )
        )
    session.commit()
    return {"champ_a": pair["champ_a"], "champ_b": pair["champ_b"], "role": pair["role"]}


def run_precompute_batch(patch: str, engine=None, pairs: list[dict] | None = None,
                          adapter_dir: Path = DEFAULT_ADAPTER_DIR, max_new_tokens: int = MAX_NEW_TOKENS) -> dict:
    """Generate and write advice for `pairs` (default: the 10-pair sample).

    Pairs already written for this patch are skipped before generation. Pairs that fail
    grounding or section splitting go in "skipped" and are never written.
    """
    if pairs is None:
        pairs = load_sample_pairs()

    session = sessionmaker(bind=engine)()

    written_pairs, skipped, already_present = [], [], []
    model = tokenizer = None
    try:
        for pair in pairs:
            if _advice_already_written(session, pair, patch):
                already_present.append({"champ_a": pair["champ_a"], "champ_b": pair["champ_b"], "role": pair["role"]})
                continue

            if model is None:
                from app.finetune.eval import load_model_and_tokenizer  # lazy, see _generate_and_check_pair

                model, tokenizer = load_model_and_tokenizer(adapter_dir)

            check = _generate_and_check_pair(pair, model, tokenizer, max_new_tokens)
            if not check["passed"]:
                skipped.append(check)
                continue
            written_pairs.append(_write_pair_sections(session, pair, patch, check["sections"]))
    finally:
        session.close()

    return {"written_pairs": written_pairs, "already_present": already_present, "skipped": skipped}


def force_regenerate_pairs(patch: str, targets: list[tuple[str, str, str]], engine=None,
                            pairs: list[dict] | None = None, adapter_dir: Path = DEFAULT_ADAPTER_DIR,
                            max_new_tokens: int = MAX_NEW_TOKENS, sampling_retry: bool = False) -> dict:
    """Regenerate exactly the (champ_a, champ_b, role) triples in `targets`, replacing their rows.

    Old rows are deleted only after the new generation passes, so a failure never loses data.
    Nothing outside `targets` is touched. Pass `pairs` to skip the CSV/Data Dragon calls (tests).
    `sampling_retry` adds sampled retries after a greedy failure (non-deterministic, opt-in).
    """
    if pairs is None:
        candidates = {
            (r["champ_a"], r["champ_b"], r["role"]): r for r in rank_real_candidate_pairs()
        }
        pairs = [build_pair_with_context(candidates[t]) for t in targets if t in candidates]

    pairs_by_key = {(p["champ_a"], p["champ_b"], p["role"]): p for p in pairs}

    session = sessionmaker(bind=engine)()
    written_pairs, skipped = [], []
    model = tokenizer = None
    try:
        for target in targets:
            pair = pairs_by_key.get(target)
            if pair is None:
                skipped.append({"champ_a": target[0], "champ_b": target[1], "role": target[2],
                                 "reason": "no_real_context_available"})
                continue

            if model is None:
                from app.finetune.eval import load_model_and_tokenizer  # lazy, see _generate_and_check_pair

                model, tokenizer = load_model_and_tokenizer(adapter_dir)

            check_fn = _generate_and_check_pair_with_sampling_retry if sampling_retry else _generate_and_check_pair
            check = check_fn(pair, model, tokenizer, max_new_tokens)
            if not check["passed"]:
                skipped.append(check)  # old rows stay
                continue

            # Passed: replace exactly this pair's rows for this patch.
            session.execute(delete(Advice).where(
                Advice.champ_a == pair["champ_a"], Advice.champ_b == pair["champ_b"],
                Advice.role == pair["role"], Advice.rank_bracket == pair["rank_bracket"],
                Advice.patch == patch,
            ))
            session.execute(delete(MatchupStat).where(
                MatchupStat.champ_a == pair["champ_a"], MatchupStat.champ_b == pair["champ_b"],
                MatchupStat.role == pair["role"], MatchupStat.rank_bracket == pair["rank_bracket"],
                MatchupStat.patch == patch,
            ))
            written_pairs.append(_write_pair_sections(session, pair, patch, check["sections"]))
    finally:
        session.close()

    return {"written_pairs": written_pairs, "skipped": skipped}


if __name__ == "__main__":
    from app.db_migrate import migrate

    server, engine = migrate()
    try:
        result = run_precompute_batch("16.15.1", engine=engine)
        print(json.dumps(result, indent=2, default=str))
        print(f"PRECOMPUTE_DONE written={len(result['written_pairs'])} "
              f"skipped={len(result['skipped'])} already_present={len(result['already_present'])}")
    finally:
        engine.dispose()
        server.cleanup()
