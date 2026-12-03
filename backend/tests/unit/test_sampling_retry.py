"""Sampling retry stops at the first passing attempt and returns the last failure if all fail."""
from app.data_pipeline.precompute import (
    MAX_SAMPLING_RETRIES,
    SAMPLING_GEN_KWARGS,
    _generate_and_check_pair_with_sampling_retry,
)

PAIR = {
    "champ_a": "Jhin", "champ_b": "Jinx", "role": "bottom",
    "win_rate": 0.5,
    "generation_prompt": (
        "Context: 10 games observed this patch between Jhin and Jinx in the "
        "bottom lane. Jhin win rate: 50%.\nJhin kit: real kit text\n"
        "Jinx kit: real kit text"
    ),
}

FAIL_OUTPUT = "Early:\nDead Ally strikes.\n\nMid:\nplay on.\n\nLate:\nclose it out."
PASS_OUTPUT = "Early:\nplay safe.\n\nMid:\nregroup.\n\nLate:\nclose it out."


def test_stops_at_first_passing_sampled_attempt_and_uses_its_result(monkeypatch):
    calls = []

    def fake_generate(model, tokenizer, prompt, max_new_tokens, **gen_kwargs):
        calls.append(gen_kwargs)
        # Greedy and first sampled attempt fail; the second sampled one passes.
        return FAIL_OUTPUT if len(calls) < 3 else PASS_OUTPUT

    monkeypatch.setattr("app.finetune.eval.generate", fake_generate)

    result = _generate_and_check_pair_with_sampling_retry(PAIR, "fake-model", "fake-tok", 400)

    assert result["passed"] is True
    assert result["sections"]["early"] == "play safe."
    assert len(calls) == 3
    assert calls[0] == {}  # greedy attempt: no decoding overrides
    assert calls[1] == SAMPLING_GEN_KWARGS
    assert calls[2] == SAMPLING_GEN_KWARGS


def test_all_three_attempts_failing_returns_last_failure_not_a_crash(monkeypatch):
    calls = []

    def fake_generate(model, tokenizer, prompt, max_new_tokens, **gen_kwargs):
        calls.append(gen_kwargs)
        return FAIL_OUTPUT

    monkeypatch.setattr("app.finetune.eval.generate", fake_generate)

    result = _generate_and_check_pair_with_sampling_retry(PAIR, "fake-model", "fake-tok", 400)

    assert result["passed"] is False
    assert result["reason"] == "grounding_failed"
    assert result["invented_phrases"] == ["Dead Ally"]
    assert len(calls) == 1 + MAX_SAMPLING_RETRIES
