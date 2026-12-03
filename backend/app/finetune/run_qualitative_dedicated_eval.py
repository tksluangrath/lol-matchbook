"""Evaluate the dedicated qualitative adapter on the 10 held-out pairs.

Prompts use each row's stored `context`, exactly what the adapter was trained on.
"""
import json
import re
from pathlib import Path

from app.finetune.eval import generate, load_jsonl, load_model_and_tokenizer
from app.finetune.qualitative_advice import fact_grounding_check, WIN_RATE_PCT_RE

DATA_PATH = Path(__file__).parent / "data" / "qualitative_advice_heldout.jsonl"
ADAPTER_DIR = Path(__file__).parent / "artifacts" / "smoke-adapter-qualitative-dedicated"
RESULTS_PATH = Path(__file__).parent / "artifacts" / "eval_results_qualitative_dedicated.json"

MAX_NEW_TOKENS = 400
# Repetition penalties were tried and dropped 7/10 to 3/10, so decode greedily with no extras.
GEN_KWARGS = {}
# Accept "Mid-game:"/"Late game:" too; the model sometimes writes them.
EARLY_RE = re.compile(r"\bEarly:")
MID_RE = re.compile(r"\bMid-?game:|\bMid:")
LATE_RE = re.compile(r"\bLate\s*game:|\bLate:")


def score_row(row: dict, model_output: str) -> dict:
    has_early = bool(EARLY_RE.search(model_output))
    has_mid = bool(MID_RE.search(model_output))
    has_late = bool(LATE_RE.search(model_output))
    sections_present = has_early and has_mid and has_late

    expected_pct = int(WIN_RATE_PCT_RE.search(row["context"]).group(1))
    grounding = fact_grounding_check(model_output, row["context"], expected_pct)
    cited_pcts = grounding["cited_percentages"]
    # Reported, not gated: only 3/40 training responses cite a win rate.
    win_rate_within_10pts = any(abs(p - expected_pct) <= 10 for p in cited_pcts) if cited_pcts else False

    return {
        "champ_a": row["champ_a"], "champ_b": row["champ_b"], "role": row["role"],
        "model_output": model_output,
        "sections_present": sections_present, "has_early": has_early, "has_mid": has_mid, "has_late": has_late,
        "grounding_passed": grounding["passed"], "invented_phrases": grounding["invented_phrases"],
        "expected_win_rate_pct": expected_pct, "cited_percentages": cited_pcts,
        "win_rate_within_10pts": win_rate_within_10pts,
        "passed": sections_present and grounding["passed"],
    }


def run_eval(adapter_dir: Path, results_path: Path, max_new_tokens: int, done_tag: str) -> None:
    rows = load_jsonl(DATA_PATH)
    model, tokenizer = load_model_and_tokenizer(adapter_dir)

    scored = []
    for row in rows:
        output = generate(model, tokenizer, row["context"], max_new_tokens, **GEN_KWARGS)
        scored.append(score_row(row, output))
        print(f"{row['champ_a']}/{row['champ_b']}: passed={scored[-1]['passed']}")

    passed = sum(r["passed"] for r in scored)
    result = {
        "qualitative_heldout_eval": {"total": len(scored), "passed": passed},
        "qualitative_heldout_rows": scored,
    }
    results_path.write_text(json.dumps(result, indent=2))
    print(f"{done_tag} passed={passed}/{len(scored)}")


if __name__ == "__main__":
    run_eval(ADAPTER_DIR, RESULTS_PATH, MAX_NEW_TOKENS, "QUALITATIVE_DEDICATED_EVAL_DONE")
