"""Turns normalized matches (see riot_client) into per-lane matchup win-rate rows.

The source has no timeline data and only Emerald games, so every row gets
phase="not_available" and rank="emerald".
"""

RANKED_SOLO_DUO_QUEUE_ID = 420
PHASE = "not_available"
RANK = "emerald"

# Riot calls support "UTILITY".
ROLE_ALIASES = {"utility": "support"}


def filter_valid_matches(matches: list[dict]) -> list[dict]:
    """Keep non-surrendered ranked solo/duo games. The CSV also has flex (440) and arena (1700)."""
    return [
        m
        for m in matches
        if not m.get("surrendered")
        and m.get("queue_id") == RANKED_SOLO_DUO_QUEUE_ID
    ]


def _lane_matchups(match: dict):
    """Yield (champ_lo, champ_hi, role, champ_lo_won) per opposing lane pair, names sorted."""
    by_role: dict[str, list[dict]] = {}
    for p in match["participants"]:
        by_role.setdefault(p["team_position"], []).append(p)

    for role, players in by_role.items():
        for i in range(len(players)):
            for j in range(i + 1, len(players)):
                a, b = players[i], players[j]
                if a["team_id"] == b["team_id"]:
                    continue
                if a["champion"] == b["champion"]:
                    continue
                lo, hi = sorted((a, b), key=lambda p: p["champion"])
                lowered = role.lower()
                yield lo["champion"], hi["champion"], ROLE_ALIASES.get(lowered, lowered), lo["win"]


def aggregate_matchup_stats(matches: list[dict]) -> list[dict]:
    """Win rate per (champ_a, champ_b, role) with champ_a < champ_b. Output order is deterministic."""

    counts: dict[tuple[str, str, str], list[int]] = {}
    for match in matches:
        for champ_a, champ_b, role, champ_a_won in _lane_matchups(match):
            key = (champ_a, champ_b, role)
            wins_games = counts.setdefault(key, [0, 0])
            wins_games[1] += 1
            if champ_a_won:
                wins_games[0] += 1

    rows = [
        {
            "champ_a": champ_a,
            "champ_b": champ_b,
            "role": role,
            "rank": RANK,
            "phase": PHASE,
            "win_rate": wins / games,
            "sample_size": games,
        }
        for (champ_a, champ_b, role), (wins, games) in counts.items()
    ]
    rows.sort(key=lambda r: (r["champ_a"], r["champ_b"], r["role"]))
    return rows


def context_sentence(champ_a: str, champ_b: str, role: str, sample_size: int, win_rate: float) -> str:
    """The "Context: N games observed..." stats sentence used in training, precompute and /ask prompts."""
    game_word = "game" if sample_size == 1 else "games"
    return (
        f"Context: {sample_size} {game_word} observed this patch between "
        f"{champ_a} and {champ_b} in the {role} lane. {champ_a} win rate: {round(win_rate * 100)}%."
    )
