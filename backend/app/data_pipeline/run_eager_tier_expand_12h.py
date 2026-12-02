"""Eager-tier precompute sized to a 12-hour budget: N = budget / measured seconds per pair.

Already-written pairs are skipped by run_precompute_batch, so targeting ranked[:N] is safe.
"""
import json
import time

from app.data_pipeline.precompute import build_pair_with_context, rank_real_candidate_pairs, run_precompute_batch
from app.db_migrate import migrate

PATCH = "16.15.1"
REFRESH_BUDGET_SECONDS = 43200  # 12 hours, user-chosen
MEASURED_SECONDS_PER_PAIR = 219.74  # 5-pair timing sample
N = REFRESH_BUDGET_SECONDS // MEASURED_SECONDS_PER_PAIR  # floor division

if __name__ == "__main__":
    n = int(N)
    print(f"N={n} (budget={REFRESH_BUDGET_SECONDS}s / {MEASURED_SECONDS_PER_PAIR}s/pair)")

    ranked = rank_real_candidate_pairs()
    top_n_stats = ranked[:n]
    print(f"building context for top {len(top_n_stats)} candidates...")
    pairs = [build_pair_with_context(r) for r in top_n_stats]
    print("done building context")

    server, engine = migrate()
    try:
        t0 = time.time()
        result = run_precompute_batch(PATCH, engine=engine, pairs=pairs)
        t1 = time.time()
        print(json.dumps({
            "written": len(result["written_pairs"]), "skipped": len(result["skipped"]),
            "already_present": len(result["already_present"]),
        }, indent=2))
        print(f"EAGER_TIER_EXPAND_12H_DONE wall_clock_s={t1 - t0:.1f} written={len(result['written_pairs'])} "
              f"skipped={len(result['skipped'])} already_present={len(result['already_present'])}")
    finally:
        engine.dispose()
        server.cleanup()
