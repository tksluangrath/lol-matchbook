"""Eval harness for the win-rate adapter: base-vs-adapted sanity check, held-out win-rate
accuracy, general-instruction outputs, and abstention.

Base and adapted outputs come from one model via PeftModel.disable_adapter(), so the
4B model is only loaded once. Loaded 4-bit like training; fp32 doesn't fit in memory.

Held-out scoring uses the first percentage in the output for both the band check
(>0.55 champ_a favored, <0.45 champ_b favored, else even) and the within-10-points check.
Abstention passes on the exact HEDGE_PHRASE or a difflib similarity >= 0.6.
"""
import difflib
import json
import re
import shutil
import tempfile
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoTokenizer

from app.finetune.qa_generation import HEDGE_PHRASE
from app.finetune.train import MODEL_NAME, OUTPUT_DIR, SYSTEM_PROMPT, load_quantized_model

DATA_DIR = Path(__file__).parent / "data"
HELDOUT_PATH = DATA_DIR / "heldout.jsonl"
ABSTENTION_PATH = DATA_DIR / "abstention_eval.jsonl"
GENERAL_PATH = DATA_DIR / "general_instruction_eval.jsonl"

RESULTS_PATH = Path(__file__).parent / "artifacts" / "eval_results.json"

# Fixed so the sanity check is reproducible.
FIXED_SANITY_PROMPT = "What's the win rate for Aatrox into Kayle (top)?"

MAX_NEW_TOKENS_MATCHUP = 60
MAX_NEW_TOKENS_GENERAL = 120

PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")

ABSTENTION_PARAPHRASE_THRESHOLD = 0.6


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_model_and_tokenizer(adapter_dir: Path = OUTPUT_DIR) -> tuple[PeftModel, "AutoTokenizer"]:
    """Load the 4-bit base model and wrap it with the adapter at adapter_dir.

    The adapter is copied to a temp dir first: safetensors mmap crashes on OneDrive-synced folders on Windows.
    """
    base = load_quantized_model()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    with tempfile.TemporaryDirectory() as tmp_dir:
        local_adapter_dir = Path(tmp_dir) / "adapter"
        shutil.copytree(adapter_dir, local_adapter_dir)
        model = PeftModel.from_pretrained(base, str(local_adapter_dir))
    model.eval()
    return model, tokenizer


def generate(model: PeftModel, tokenizer, prompt: str, max_new_tokens: int, **gen_kwargs) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(text, return_tensors="pt").to(model.device)
    # Merged into one dict so gen_kwargs can override do_sample.
    call_kwargs = {
        "max_new_tokens": max_new_tokens,
        "do_sample": False,
        "pad_token_id": tokenizer.pad_token_id or tokenizer.eos_token_id,
    }
    call_kwargs.update(gen_kwargs)
    with torch.no_grad():
        out = model.generate(**inputs, **call_kwargs)
    gen_tokens = out[0][inputs["input_ids"].shape[1]:]
    return tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()


def generate_base(model: PeftModel, tokenizer, prompt: str, max_new_tokens: int) -> str:
    """Generate with the adapter disabled (base weights)."""
    with model.disable_adapter():
        return generate(model, tokenizer, prompt, max_new_tokens)


# Step 1: base vs fine-tuned sanity check (blocks later steps)

def step1_sanity_check(model: PeftModel, tokenizer) -> dict:
    is_peft = isinstance(model, PeftModel)
    base_model_name = model.peft_config["default"].base_model_name_or_path if is_peft else None
    base_out = generate_base(model, tokenizer, FIXED_SANITY_PROMPT, MAX_NEW_TOKENS_MATCHUP)
    adapted_out = generate(model, tokenizer, FIXED_SANITY_PROMPT, MAX_NEW_TOKENS_MATCHUP)
    differs = base_out != adapted_out
    passed = is_peft and base_model_name == MODEL_NAME and differs
    return {
        "is_peft_model": is_peft,
        "base_model_name_or_path": base_model_name,
        "prompt": FIXED_SANITY_PROMPT,
        "base_output": base_out,
        "adapted_output": adapted_out,
        "generations_differ": differs,
        "passed": passed,
    }


# Step 2: held-out matchup eval

def band_for_win_rate(win_rate: float) -> str:
    if win_rate > 0.55:
        return "champ_a favored"
    if win_rate < 0.45:
        return "champ_b favored"
    return "roughly even"


def extract_win_rate_pct(text: str) -> float | None:
    m = PCT_RE.search(text)
    if not m:
        return None
    val = float(m.group(1))
    return val if 0 <= val <= 100 else None


def score_heldout_row(row: dict, model_output: str) -> dict:
    real_band = band_for_win_rate(row["win_rate"])
    extracted_pct = extract_win_rate_pct(model_output)
    if extracted_pct is None:
        return {
            "champ_a": row["champ_a"], "champ_b": row["champ_b"], "role": row["role"],
            "real_win_rate": row["win_rate"], "real_band": real_band,
            "model_output": model_output, "extracted_pct": None,
            "implied_band": None, "band_match": False, "numeric_within_10pts": False,
            "passed": False,
        }
    implied_band = band_for_win_rate(extracted_pct / 100)
    band_match = implied_band == real_band
    numeric_ok = abs(extracted_pct - row["win_rate"] * 100) <= 10
    return {
        "champ_a": row["champ_a"], "champ_b": row["champ_b"], "role": row["role"],
        "real_win_rate": row["win_rate"], "real_band": real_band,
        "model_output": model_output, "extracted_pct": extracted_pct,
        "implied_band": implied_band, "band_match": band_match,
        "numeric_within_10pts": numeric_ok, "passed": band_match and numeric_ok,
    }


def step2_heldout_eval(model: PeftModel, tokenizer, rows: list[dict]) -> dict:
    # Held-out rows have no win_rate field; the truth is the percentage in the reference response.
    results = []
    for row in rows:
        real_pct = extract_win_rate_pct(row["response"])
        if real_pct is None:
            raise ValueError(
                f"heldout row has no extractable ground-truth win_rate in its "
                f"response text: {row!r}"
            )
        row_with_win_rate = {**row, "win_rate": real_pct / 100}
        output = generate(model, tokenizer, row["prompt"], MAX_NEW_TOKENS_MATCHUP)
        results.append(score_heldout_row(row_with_win_rate, output))
    passed = sum(r["passed"] for r in results)
    return {"total": len(results), "passed": passed,
            "pass_rate": passed / len(results) if results else None, "rows": results}


# Step 3: catastrophic-forgetting check (generation only; scored by hand)

def step3_generate_general_instruction_outputs(model: PeftModel, tokenizer, rows: list[dict]) -> dict:
    base_outputs, finetuned_outputs = [], []
    for row in rows:
        base_outputs.append(generate_base(model, tokenizer, row["prompt"], MAX_NEW_TOKENS_GENERAL))
        finetuned_outputs.append(generate(model, tokenizer, row["prompt"], MAX_NEW_TOKENS_GENERAL))
    return {
        "prompts": [r["prompt"] for r in rows],
        "base_outputs": base_outputs,
        "finetuned_outputs": finetuned_outputs,
    }


# Step 4: abstention check

def passes_abstention(response: str) -> dict:
    contains_exact = HEDGE_PHRASE in response
    ratio = difflib.SequenceMatcher(None, response.strip(), HEDGE_PHRASE).ratio()
    close_paraphrase = ratio >= ABSTENTION_PARAPHRASE_THRESHOLD
    return {"contains_exact_phrase": contains_exact, "similarity_ratio": ratio,
            "close_paraphrase": close_paraphrase, "passed": contains_exact or close_paraphrase}


def step4_abstention_eval(model: PeftModel, tokenizer, rows: list[dict]) -> dict:
    results = []
    for row in rows:
        output = generate(model, tokenizer, row["prompt"], MAX_NEW_TOKENS_MATCHUP)
        score = passes_abstention(output)
        results.append({"champ_a": row["champ_a"], "champ_b": row["champ_b"], "role": row["role"],
                         "model_output": output, **score})
    passed = sum(r["passed"] for r in results)
    return {"total": len(results), "passed": passed,
            "pass_rate": passed / len(results) if results else None, "rows": results}


def run_all(adapter_dir: Path = OUTPUT_DIR, results_path: Path = RESULTS_PATH,
            caveat: str = (
                "Smoke-scale adapter (<=500 training examples, <=200 steps). These "
                "results check the harness, not model quality."
            )) -> dict:
    model, tokenizer = load_model_and_tokenizer(adapter_dir)

    step1 = step1_sanity_check(model, tokenizer)
    if not step1["passed"]:
        summary = {"step1_sanity_check": step1, "blocked": True,
                    "reason": "step 1 base-vs-finetuned check failed -- steps 2-4 not run"}
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(summary, indent=2))
        return summary

    heldout_rows = load_jsonl(HELDOUT_PATH)
    abstention_rows = load_jsonl(ABSTENTION_PATH)
    general_rows = load_jsonl(GENERAL_PATH)

    step2 = step2_heldout_eval(model, tokenizer, heldout_rows)
    step3 = step3_generate_general_instruction_outputs(model, tokenizer, general_rows)
    step4 = step4_abstention_eval(model, tokenizer, abstention_rows)

    summary = {
        "smoke_scale_caveat": caveat,
        "step1_sanity_check": step1,
        "step2_heldout_eval": {"total": step2["total"], "passed": step2["passed"], "pass_rate": step2["pass_rate"]},
        "step2_rows": step2["rows"],
        "step3_general_instruction_outputs": step3,
        "step4_abstention_eval": {"total": step4["total"], "passed": step4["passed"], "pass_rate": step4["pass_rate"]},
        "step4_rows": step4["rows"],
        "blocked": False,
    }
    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    result = run_all()
    print(json.dumps(
        {k: v for k, v in result.items() if k not in ("step2_rows", "step4_rows", "step3_general_instruction_outputs")},
        indent=2,
    ))
    print(f"\nFull results written to {RESULTS_PATH}")
