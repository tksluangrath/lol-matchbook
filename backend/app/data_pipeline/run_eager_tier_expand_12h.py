"""Eager-tier precompute sized to a 12-hour budget: N = budget / measured seconds per pair.

Already-written pairs are skipped by run_precompute_batch, so targeting ranked[:N] is safe.
"""
from app.data_pipeline.run_eager_tier_topn import main

REFRESH_BUDGET_SECONDS = 43200  # 12 hours, user-chosen
MEASURED_SECONDS_PER_PAIR = 219.74  # 5-pair timing sample

if __name__ == "__main__":
    main(REFRESH_BUDGET_SECONDS, MEASURED_SECONDS_PER_PAIR, "EAGER_TIER_EXPAND_12H_DONE")
