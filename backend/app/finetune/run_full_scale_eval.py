"""Run eval.py against the full-scale adapter, writing to its own results file."""
import json
from pathlib import Path

from app.finetune.eval import run_all

ADAPTER_DIR = Path(__file__).parent / "artifacts" / "full-scale-adapter"
RESULTS_PATH = Path(__file__).parent / "artifacts" / "eval_results_full_scale.json"

CAVEAT = (
    "Full-scale run: balanced (50/50 oversampled) training set, 5 epochs "
    "(1745 steps) on an RTX 2070 SUPER (8GB)."
)

if __name__ == "__main__":
    summary = run_all(adapter_dir=ADAPTER_DIR, results_path=RESULTS_PATH, caveat=CAVEAT)
    print(json.dumps(
        {k: v for k, v in summary.items() if k not in ("step2_rows", "step4_rows", "step3_general_instruction_outputs")},
        indent=2,
    ))
    print(f"\nFull results written to {RESULTS_PATH}")
    print("FULL_SCALE_EVAL_DONE")
