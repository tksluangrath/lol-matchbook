"""oversample_to_count. 40 qualitative rows -> 200 means exactly 5 copies each."""
import json
from collections import Counter
from pathlib import Path

from app.finetune.train import oversample_to_count

SEED = 42
QUAL_TRAIN_PATH = Path(__file__).resolve().parents[2] / "app" / "finetune" / "data" / "qualitative_advice_train.jsonl"


def _load_qualitative_rows():
    return [json.loads(l) for l in QUAL_TRAIN_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_real_qualitative_train_file_has_40_rows():
    assert len(_load_qualitative_rows()) == 40


def test_output_is_exactly_target_count():
    rows = _load_qualitative_rows()
    result = oversample_to_count(rows, target_count=200, seed=SEED)
    assert len(result) == 200


def test_every_row_appears_exactly_five_times_no_remainder():
    rows = _load_qualitative_rows()
    result = oversample_to_count(rows, target_count=200, seed=SEED)
    counts = Counter(json.dumps(r, sort_keys=True) for r in result)
    assert len(counts) == 40
    assert all(c == 5 for c in counts.values())


def test_small_synthetic_case_with_nonzero_remainder():
    # 3 rows -> 7: two full copies plus one sampled extra.
    rows = [{"id": 1}, {"id": 2}, {"id": 3}]
    result = oversample_to_count(rows, target_count=7, seed=SEED)
    assert len(result) == 7
    counts = Counter(r["id"] for r in result)
    assert sorted(counts.values()) == [2, 2, 3]


def test_same_seed_is_deterministic():
    rows = _load_qualitative_rows()
    result_a = oversample_to_count(rows, target_count=200, seed=SEED)
    result_b = oversample_to_count(rows, target_count=200, seed=SEED)
    assert result_a == result_b


def test_no_remainder_sampling_call_when_target_is_exact_multiple():
    # 80 = 2 x 40, so every row appears exactly twice.
    rows = _load_qualitative_rows()
    result = oversample_to_count(rows, target_count=80, seed=SEED)
    counts = Counter(json.dumps(r, sort_keys=True) for r in result)
    assert all(c == 2 for c in counts.values())
