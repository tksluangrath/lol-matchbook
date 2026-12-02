"""Evaluate the v2 qualitative adapter on the same 10 held-out pairs, with v1's scoring."""
import json
from pathlib import Path

from app.finetune.eval import generate, load_model_and_tokenizer
from app.finetune.run_qualitative_dedicated_eval import DATA_PATH, GEN_KWARGS, score_row

ADAPTER_DIR = Path(__file__).parent / "artifacts" / "smoke-adapter-qualitative-dedicated-v2"
RESULTS_PATH = Path(__file__).parent / "artifacts" / "eval_results_qualitative_dedicated_v2.json"
# v2 training responses run up to 400 tokens, so allow more headroom than v1.
MAX_NEW_TOKENS = 600

if __name__ == "__main__":
    rows = [json.loads(l) for l in DATA_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    model, tokenizer = load_model_and_tokenizer(ADAPTER_DIR)

    scored = []
    for row in rows:
        output = generate(model, tokenizer, row["context"], MAX_NEW_TOKENS, **GEN_KWARGS)
        scored.append(score_row(row, output))
        print(f"{row['champ_a']}/{row['champ_b']}: passed={scored[-1]['passed']}")

    passed = sum(r["passed"] for r in scored)
    result = {
        "qualitative_heldout_eval": {"total": len(scored), "passed": passed},
        "qualitative_heldout_rows": scored,
    }
    RESULTS_PATH.write_text(json.dumps(result, indent=2))
    print(f"QUALITATIVE_DEDICATED_V2_EVAL_DONE passed={passed}/{len(scored)}")
