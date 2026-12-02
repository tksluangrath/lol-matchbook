"""Qualitative early/mid/late advice data: Data Dragon kit text, prompts, and a grounding filter.

The grounding filter is a heuristic: capitalized 2-4 word phrases must appear in the kit text,
and any cited percentage must match the pair's win rate.
"""
import functools
import re

import requests

from app.retrieval.index import champion_text

DDRAGON_DETAIL_URL = (
    "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion/{champ}.json"
)
DDRAGON_CHAMPION_LIST_URL = "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion.json"
PATCH = "16.15.1"


@functools.lru_cache(maxsize=8)
def _real_champion_keys(patch: str) -> dict[str, str]:
    """{lowercased key: Data Dragon key}. Match data spells some names differently ("FiddleSticks")."""
    resp = requests.get(DDRAGON_CHAMPION_LIST_URL.format(patch=patch), timeout=15)
    resp.raise_for_status()
    return {k.lower(): k for k in resp.json()["data"]}


def resolve_champ_key(champ_key: str, patch: str = PATCH) -> str:
    """Data Dragon key for champ_key, case-insensitive; unknown names pass through so the fetch fails loudly."""
    return _real_champion_keys(patch).get(champ_key.lower(), champ_key)

CAPITALIZED_PHRASE_RE = re.compile(r"\b[A-Z][a-zA-Z']*(?:\s+[A-Z][a-zA-Z']*){1,3}\b")
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
WIN_RATE_PCT_RE = re.compile(r"win rate:\s*(\d{1,3})%")

# Words capitalized only because they start a sentence; never the start of an ability name.
_NON_ABILITY_LEAD_WORDS = {
    "if", "when", "while", "since", "because", "after", "before", "use",
    "avoid", "early", "mid", "late", "as", "so", "but", "and", "then",
    "this", "that", "these", "those", "here", "there", "overall",
}


def select_pairs(rows: list[dict], n: int) -> list[dict]:
    """Up to n rows, one per pair (first row wins), sorted by (champ_a, champ_b)."""
    seen: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["champ_a"], row["champ_b"])
        if key not in seen:
            seen[key] = row
    ordered_keys = sorted(seen.keys())[:n]
    return [seen[k] for k in ordered_keys]


def fetch_champion_detail(champ_key: str, patch: str = PATCH) -> dict:
    real_key = resolve_champ_key(champ_key, patch)
    resp = requests.get(DDRAGON_DETAIL_URL.format(patch=patch, champ=real_key), timeout=15)
    resp.raise_for_status()
    return resp.json()["data"][real_key]


def win_rate_context_block(row: dict) -> str:
    """The 'Context: ...' block of a *_context.jsonl row's prompt (before '\\nQuestion:')."""
    return row["prompt"].split("\nQuestion:")[0]


def real_win_rate_pct(row: dict) -> int:
    """Win rate percentage from the row's context block."""
    m = WIN_RATE_PCT_RE.search(row["prompt"])
    if not m:
        raise ValueError(f"row has no win-rate context block: {row!r}")
    return int(m.group(1))


def ability_names(champ_detail: dict) -> list[str]:
    """Passive and spell names, in kit order."""
    names = []
    passive = champ_detail.get("passive")
    if passive and passive.get("name"):
        names.append(passive["name"])
    for spell in champ_detail.get("spells", []):
        if spell.get("name"):
            names.append(spell["name"])
    return names


def ability_whitelist_block(champ_a: str, champ_a_detail: dict, champ_b: str, champ_b_detail: dict) -> str:
    """Exact ability names for both champions, so the model stops misspelling them ("Primal Howls")."""
    a_names = ", ".join(ability_names(champ_a_detail))
    b_names = ", ".join(ability_names(champ_b_detail))
    return (
        f"{champ_a}'s real abilities: {a_names}. {champ_b}'s real abilities: {b_names}. "
        "Only reference ability names from these two lists, spelled exactly as given."
    )


def build_generation_prompt(row: dict, champ_a_detail: dict, champ_b_detail: dict) -> str:
    win_rate_ctx = win_rate_context_block(row)
    champ_a_kit = f"{row['champ_a']} kit: {champion_text(champ_a_detail)}"
    champ_b_kit = f"{row['champ_b']} kit: {champion_text(champ_b_detail)}"
    whitelist = ability_whitelist_block(row["champ_a"], champ_a_detail, row["champ_b"], champ_b_detail)
    return (
        f"{win_rate_ctx}\n{champ_a_kit}\n{champ_b_kit}\n{whitelist}\n"
        "Instruction: Using only the facts given above, write strategic "
        f"{row['role']}-lane matchup advice in exactly three labeled "
        "sections: Early:, Mid:, Late:. Do not cite any ability, item, or "
        "statistic that is not stated above."
    )


def fact_grounding_check(generated_text: str, kit_context_text: str, expected_win_rate_pct: int) -> dict:
    """Heuristic: flag capitalized phrases missing from the kit text and percentages that don't match."""
    phrases = set(CAPITALIZED_PHRASE_RE.findall(generated_text))
    phrases = {p for p in phrases if p.split()[0].lower() not in _NON_ABILITY_LEAD_WORDS}
    invented_phrases = sorted(p for p in phrases if p not in kit_context_text)
    cited_pcts = [float(m) for m in PCT_RE.findall(generated_text)]
    mismatched_pcts = [p for p in cited_pcts if abs(p - expected_win_rate_pct) > 0.5]
    return {
        "invented_phrases": invented_phrases,
        "cited_percentages": cited_pcts,
        "mismatched_percentages": mismatched_pcts,
        "passed": not invented_phrases and not mismatched_pcts,
    }
