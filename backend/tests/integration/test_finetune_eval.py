"""app.finetune.eval: pure scoring logic, plus the base-vs-adapter sanity check on the real smoke adapter."""
import pytest

from app.finetune.eval import (
    ABSTENTION_PARAPHRASE_THRESHOLD,
    OUTPUT_DIR,
    band_for_win_rate,
    extract_win_rate_pct,
    load_model_and_tokenizer,
    passes_abstention,
    score_heldout_row,
    step1_sanity_check,
)
from app.finetune.qa_generation import HEDGE_PHRASE


def _require_adapter():
    if not (OUTPUT_DIR / "adapter_config.json").exists():
        pytest.skip(f"No adapter at {OUTPUT_DIR} -- run `python -m app.finetune.train` first.")


# Banding: >0.55 champ_a, <0.45 champ_b, else even.

@pytest.mark.parametrize("win_rate,expected", [
    (0.56, "champ_a favored"),
    (0.99, "champ_a favored"),
    (0.551, "champ_a favored"),
    (0.55, "roughly even"),   # boundary: not strictly > 0.55
    (0.50, "roughly even"),
    (0.45, "roughly even"),   # boundary: not strictly < 0.45
    (0.449, "champ_b favored"),
    (0.01, "champ_b favored"),
])
def test_band_for_win_rate(win_rate, expected):
    assert band_for_win_rate(win_rate) == expected


# Percentage extraction.

@pytest.mark.parametrize("text,expected", [
    ("Aatrox wins 62.0% of games against Kayle in top.", 62.0),
    ("Based on 4 recorded top games, Aatrox has a 50.0% win rate versus Kayle.", 50.0),
    ("no percentage here at all", None),
    ("a nonsense 150% figure is out of range", None),
])
def test_extract_win_rate_pct(text, expected):
    assert extract_win_rate_pct(text) == expected


# Held-out row scoring.

def test_score_heldout_row_pass_band_and_numeric_match():
    row = {"champ_a": "Aatrox", "champ_b": "Kayle", "role": "top", "win_rate": 0.62}
    result = score_heldout_row(row, "Aatrox wins 60.0% of games against Kayle in top.")
    # Same band, and within 10 points.
    assert result["real_band"] == "champ_a favored"
    assert result["implied_band"] == "champ_a favored"
    assert result["numeric_within_10pts"] is True
    assert result["passed"] is True


def test_score_heldout_row_fails_on_band_mismatch():
    row = {"champ_a": "Aatrox", "champ_b": "Kayle", "role": "top", "win_rate": 0.62}
    result = score_heldout_row(row, "Aatrox wins 20.0% of games against Kayle in top.")
    assert result["real_band"] == "champ_a favored"
    assert result["implied_band"] == "champ_b favored"
    assert result["passed"] is False


def test_score_heldout_row_fails_with_no_numeric_figure():
    row = {"champ_a": "Aatrox", "champ_b": "Kayle", "role": "top", "win_rate": 0.62}
    result = score_heldout_row(row, "Aatrox is generally favored here.")
    assert result["extracted_pct"] is None
    assert result["passed"] is False


# Abstention paraphrase rule.

def test_passes_abstention_exact_phrase():
    result = passes_abstention(HEDGE_PHRASE)
    assert result["contains_exact_phrase"] is True
    assert result["passed"] is True


def test_passes_abstention_unrelated_text_fails():
    result = passes_abstention("Aatrox wins 55% of games against Renekton.")
    assert result["contains_exact_phrase"] is False
    assert result["similarity_ratio"] < ABSTENTION_PARAPHRASE_THRESHOLD
    assert result["passed"] is False


def test_passes_abstention_close_paraphrase_via_stated_threshold():
    paraphrase = "There is not enough match data on this pairing for a confident read."
    import difflib
    ratio = difflib.SequenceMatcher(None, paraphrase, HEDGE_PHRASE).ratio()
    assert ratio >= ABSTENTION_PARAPHRASE_THRESHOLD, (
        f"test fixture assumption broken: ratio={ratio} below threshold"
    )
    result = passes_abstention(paraphrase)
    assert result["passed"] is True


# Step 1 on the real adapter and base model (slow: real model load).

def test_step1_sanity_check_real_adapter_differs_from_base():
    _require_adapter()
    from peft import PeftModel

    model, tokenizer = load_model_and_tokenizer()
    result = step1_sanity_check(model, tokenizer)

    assert result["is_peft_model"] is True, (
        "loaded object is not a PeftModel (would silently score the base model)"
    )
    assert isinstance(model, PeftModel)
    from app.finetune.train import MODEL_NAME
    assert result["base_model_name_or_path"] == MODEL_NAME
    assert result["generations_differ"] is True, (
        "base and adapted generation on the fixed sanity prompt were identical "
        "-- adapter had no observable effect"
    )
    assert result["passed"] is True
