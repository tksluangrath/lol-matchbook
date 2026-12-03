"""Regenerate top-109 pairs still missing Advice, with sampled retries after a greedy failure."""
from app.data_pipeline.run_ability_whitelist_retry import main

if __name__ == "__main__":
    main(sampling_retry=True, done_tag="SAMPLING_RETRY_DONE")
