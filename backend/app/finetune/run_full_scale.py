"""Full-scale QLoRA fine-tune on the balanced data set.

batch_size=4 with paged_adamw_8bit and max_length=256 (examples are 41-63 tokens) fits in 8GB
VRAM at ~6.7s/step, ~3.3h for 5 epochs. adamw_torch at 512 spilled into shared GPU memory and stalled.
"""
import json
import time
from pathlib import Path

from app.finetune.train import DATA_PATH, oversample_to_balance, run_training

OUTPUT_DIR = Path(__file__).parent / "artifacts" / "full-scale-adapter"
LOG_HISTORY_PATH = Path(__file__).parent / "artifacts" / "full_scale_log_history.json"

PER_DEVICE_TRAIN_BATCH_SIZE = 4
GRADIENT_ACCUMULATION_STEPS = 2
NUM_TRAIN_EPOCHS = 5.0
MAX_LENGTH = 256
OPTIM = "paged_adamw_8bit"

if __name__ == "__main__":
    rows = [json.loads(l) for l in Path(DATA_PATH).read_text(encoding="utf-8").splitlines() if l.strip()]
    abstention = [r for r in rows if r["is_abstention"]]
    non_abstention = [r for r in rows if not r["is_abstention"]]
    balanced = oversample_to_balance(abstention, non_abstention, seed=42)
    print(f"balanced training set: {len(balanced)} rows "
          f"({len(abstention)} abstention, {len(balanced) - len(abstention)} non-abstention)")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    losses, trainer = run_training(
        rows=balanced,
        output_dir=OUTPUT_DIR,
        per_device_train_batch_size=PER_DEVICE_TRAIN_BATCH_SIZE,
        gradient_accumulation_steps=GRADIENT_ACCUMULATION_STEPS,
        max_steps=-1,
        num_train_epochs=NUM_TRAIN_EPOCHS,
        max_length=MAX_LENGTH,
        optim=OPTIM,
        save=True,
    )
    t1 = time.time()

    LOG_HISTORY_PATH.write_text(json.dumps(trainer.state.log_history, indent=2))

    print(f"FULL_SCALE_TRAIN_DONE wall_clock_s={t1 - t0:.1f} logged_losses={losses}")
