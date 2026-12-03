"""Evaluate the v2 qualitative adapter on the same 10 held-out pairs, with v1's scoring."""
from pathlib import Path

from app.finetune.run_qualitative_dedicated_eval import run_eval

ADAPTER_DIR = Path(__file__).parent / "artifacts" / "smoke-adapter-qualitative-dedicated-v2"
RESULTS_PATH = Path(__file__).parent / "artifacts" / "eval_results_qualitative_dedicated_v2.json"
# v2 training responses run up to 400 tokens, so allow more headroom than v1.
MAX_NEW_TOKENS = 600

if __name__ == "__main__":
    run_eval(ADAPTER_DIR, RESULTS_PATH, MAX_NEW_TOKENS, "QUALITATIVE_DEDICATED_V2_EVAL_DONE")
