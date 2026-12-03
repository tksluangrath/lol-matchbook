"""Eager-tier precompute sized to an 8-hour budget: N = budget / measured seconds per pair.

One generation covers all three phases, and there is only one rank bracket.
"""
import json
import time

from app.data_pipeline.precompute import build_pair_with_context, rank_real_candidate_pairs, run_precompute_batch
from app.db_migrate import migrate

PATCH = "16.15.1"
REFRESH_BUDGET_SECONDS = 28800  # 8 hours
MEASURED_SECONDS_PER_PAIR = 263.87  # 5-pair timing sample


def main(budget_s: int = REFRESH_BUDGET_SECONDS, s_per_pair: float = MEASURED_SECONDS_PER_PAIR,
         done_tag: str = "EAGER_TIER_TOPN_DONE") -> None:
    n = int(budget_s // s_per_pair)
    print(f"N={n} (budget={budget_s}s / {s_per_pair}s/pair)")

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
        print(f"{done_tag} wall_clock_s={t1 - t0:.1f} written={len(result['written_pairs'])} "
              f"skipped={len(result['skipped'])} already_present={len(result['already_present'])}")
    finally:
        engine.dispose()
        server.cleanup()


if __name__ == "__main__":
    main()
