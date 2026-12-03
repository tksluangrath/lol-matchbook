"""Match-data loading. Produces the normalized match shape aggregate.py consumes:

    {
        "match_id": str,
        "queue_id": int,
        "surrendered": bool,
        "participants": [
            {"champion": str, "team_position": str, "team_id": int, "win": bool},  # team_id 100 | 200
            ...
        ],
    }

Only the BoostedJonP HF CSV export is supported; there's no live Riot API client yet.
"""
import csv


def load_hf_csv_matches(csv_path: str) -> list[dict]:
    """Group the BoostedJonP CSV (one row per player-match) into normalized matches.

    The CSV has duplicate participant rows (~9.2K of ~24.6K), deduped per match, and rows
    with no team_position, which are skipped.
    """
    by_match: dict[str, dict] = {}
    seen_participants: dict[str, set] = {}

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            position = row["team_position"]
            if not position:
                continue

            match_id = row["match_id"]
            match = by_match.setdefault(
                match_id,
                {
                    "match_id": match_id,
                    "queue_id": int(row["queue_id"]),
                    "surrendered": row["game_ended_in_surrender"].strip().upper() == "TRUE",
                    "participants": [],
                },
            )

            dedup_key = (row["champion_name"], position, row["team_id"], row["win"])
            seen = seen_participants.setdefault(match_id, set())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            match["participants"].append(
                {
                    "champion": row["champion_name"],
                    "team_position": position,
                    "team_id": int(row["team_id"]),
                    "win": row["win"].strip().upper() == "TRUE",
                }
            )

    return list(by_match.values())
