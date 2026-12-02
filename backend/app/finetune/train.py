"""QLoRA fine-tune of Qwen3-4B-Instruct with bitsandbytes 4-bit (works on CPU too, just slowly).

Defaults are the smoke-scale run: at most 500 sampled rows and 200 steps.
"""
import json
import random
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

from app.finetune.prompts import SYSTEM_PROMPT

MODEL_NAME = "Qwen/Qwen3-4B-Instruct-2507"
DATA_PATH = Path(__file__).parent / "data" / "train.jsonl"
OUTPUT_DIR = Path(__file__).parent / "artifacts" / "smoke-adapter"

SAMPLE_SEED = 42
MAX_EXAMPLES = 500
MAX_STEPS = 200
LOG_EVERY = 10

TARGET_MODULES = [
    "q_proj",
    "k_proj",
    "v_proj",
    "o_proj",
    "gate_proj",
    "up_proj",
    "down_proj",
]


def load_sampled_examples(path: Path = DATA_PATH, max_examples: int = MAX_EXAMPLES,
                           seed: int = SAMPLE_SEED) -> list[dict]:
    """Seeded random sample of at most max_examples rows from path."""
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    rng = random.Random(seed)
    if len(rows) <= max_examples:
        return rows
    return rng.sample(rows, max_examples)


def stratified_sample(rows: list[dict], n_abstention: int, n_non_abstention: int,
                       seed: int) -> list[dict]:
    """Exactly n_abstention abstention rows plus n_non_abstention others, sampled without replacement."""
    abstention_rows = [r for r in rows if r["is_abstention"]]
    non_abstention_rows = [r for r in rows if not r["is_abstention"]]
    rng = random.Random(seed)
    return rng.sample(abstention_rows, n_abstention) + rng.sample(non_abstention_rows, n_non_abstention)


def oversample_to_count(rows: list[dict], target_count: int, seed: int) -> list[dict]:
    """Repeat rows to exactly target_count (>= len(rows)); every row appears before any repeats."""
    n = len(rows)
    full_repeats = target_count // n
    remainder = target_count % n

    oversampled = rows * full_repeats
    if remainder:
        oversampled += random.Random(seed).sample(rows, remainder)
    return oversampled


def oversample_to_balance(abstention_rows: list[dict], non_abstention_rows: list[dict],
                           seed: int) -> list[dict]:
    """All abstention rows plus non-abstention rows oversampled to the same count."""
    oversampled_non_abstention = oversample_to_count(non_abstention_rows, len(abstention_rows), seed)
    return list(abstention_rows) + oversampled_non_abstention


def build_dataset(rows: list[dict], tokenizer) -> Dataset:
    texts = []
    for r in rows:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": r["prompt"]},
            {"role": "assistant", "content": r["response"]},
        ]
        texts.append(tokenizer.apply_chat_template(messages, tokenize=False))
    return Dataset.from_list([{"text": t} for t in texts])


def load_quantized_model():
    """NF4 4-bit model on CUDA if available, else CPU."""
    on_cuda = torch.cuda.is_available()
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_compute_dtype=torch.bfloat16 if on_cuda else torch.float32,
    )
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_NAME, quantization_config=bnb_config, device_map="auto" if on_cuda else "cpu"
    )
    return model


def build_peft_model(model):
    model = prepare_model_for_kbit_training(model)
    lora_config = LoraConfig(
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        target_modules=TARGET_MODULES,
        task_type="CAUSAL_LM",
    )
    return get_peft_model(model, lora_config)


def run_training(rows: list[dict] | None = None, output_dir: Path = OUTPUT_DIR,
                  per_device_train_batch_size: int = 2, gradient_accumulation_steps: int = 1,
                  max_steps: int = MAX_STEPS, num_train_epochs: float | None = None,
                  max_length: int = 512, optim: str = "adamw_torch",
                  save: bool = True) -> tuple[list[float], object]:
    """Run a QLoRA fine-tune; returns (logged losses, trainer). Defaults are the smoke run.

    To train by epochs, pass num_train_epochs with max_steps=-1.
    """
    if rows is None:
        rows = load_sampled_examples()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    dataset = build_dataset(rows, tokenizer)

    model = load_quantized_model()
    model = build_peft_model(model)

    on_cuda = torch.cuda.is_available()
    extra_args = {"num_train_epochs": num_train_epochs} if num_train_epochs is not None else {}
    sft_config = SFTConfig(
        output_dir=str(output_dir),
        per_device_train_batch_size=per_device_train_batch_size,
        gradient_accumulation_steps=gradient_accumulation_steps,
        max_steps=max_steps,
        logging_steps=LOG_EVERY,
        **extra_args,
        learning_rate=2e-4,
        max_length=max_length,
        optim=optim,
        report_to="none",
        gradient_checkpointing=on_cuda,
        seed=SAMPLE_SEED,
        bf16=on_cuda,
        fp16=False,
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=dataset,
        processing_class=tokenizer,
    )
    trainer.train()

    if save:
        trainer.save_model(str(output_dir))
        tokenizer.save_pretrained(str(output_dir))

    losses = [entry["loss"] for entry in trainer.state.log_history if "loss" in entry]
    return losses, trainer


if __name__ == "__main__":
    logged_losses, _ = run_training()
    print("Logged losses:", logged_losses)
