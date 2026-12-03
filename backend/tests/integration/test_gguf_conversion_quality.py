"""Quality gate for the Q4_K_M GGUF build: section split and grounding on the Aatrox/Kayle prompt.

Known red: the quantized model writes "Early Game:" style labels, so the section test currently fails.
"""
import json
from pathlib import Path

import pytest

from app.data_pipeline.precompute import split_into_sections
from app.finetune.qualitative_advice import fact_grounding_check
from app.finetune.train import SYSTEM_PROMPT

GGUF_PATH = (
    Path(__file__).resolve().parents[2] / "app" / "finetune" / "artifacts"
    / "gguf-qualitative-v2" / "merged-qualitative-v2-Q4_K_M.gguf"
)
HELDOUT_PATH = Path(__file__).resolve().parents[2] / "app" / "finetune" / "data" / "qualitative_advice_heldout.jsonl"


def _require_gguf():
    if not GGUF_PATH.exists():
        pytest.skip(f"No GGUF model at {GGUF_PATH} -- run the GGUF conversion first.")
    pytest.importorskip("llama_cpp")


def _aatrox_kayle_row() -> dict:
    for line in HELDOUT_PATH.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["champ_a"] == "Aatrox" and row["champ_b"] == "Kayle":
            return row
    raise AssertionError("Aatrox/Kayle row not found in qualitative_advice_heldout.jsonl")


@pytest.fixture(scope="module")
def gguf_aatrox_kayle_output() -> tuple[str, str]:
    """One greedy CPU generation, shared by both tests. Returns (text, prompt)."""
    _require_gguf()
    from llama_cpp import Llama

    row = _aatrox_kayle_row()
    prompt = row["context"]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    llm = Llama(model_path=str(GGUF_PATH), n_ctx=4096, n_threads=8, n_gpu_layers=0, verbose=False)
    out = llm.create_chat_completion(messages=messages, max_tokens=400, temperature=0.0)
    text = out["choices"][0]["message"]["content"]
    return text, prompt


def test_gguf_output_has_all_three_sections(gguf_aatrox_kayle_output):
    text, _ = gguf_aatrox_kayle_output
    sections = split_into_sections(text)
    assert sections is not None, (
        "GGUF output could not be split into early/mid/late sections -- "
        f"generated text was:\n{text}"
    )
    assert set(sections) == {"early", "mid", "late"}
    assert all(sections[phase].strip() for phase in ("early", "mid", "late"))


def test_gguf_output_passes_fact_grounding(gguf_aatrox_kayle_output):
    text, prompt = gguf_aatrox_kayle_output
    grounding = fact_grounding_check(text, prompt, expected_win_rate_pct=50)
    assert grounding["passed"], f"grounding failed: {grounding}"
