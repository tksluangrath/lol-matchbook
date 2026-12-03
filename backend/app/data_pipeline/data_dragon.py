"""Data Dragon static assets. Use it for ability text only; its balance numbers can be stale.

champion.json includes game-mode variants (e.g. "Jade_Ahri") that share a name with the real
champion. When names collide, keep the key without an underscore.
"""

import requests

DDRAGON_VERSIONS_URL = "https://ddragon.leagueoflegends.com/api/versions.json"
DDRAGON_CHAMPION_URL = "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion.json"


def get_current_patch() -> str:
    """Fetch the live current patch version from the Data Dragon versions endpoint."""
    resp = requests.get(DDRAGON_VERSIONS_URL, timeout=10)
    resp.raise_for_status()
    versions = resp.json()
    return versions[0]


def fetch_champion_data(patch: str) -> dict:
    """{champ_key: champ_data} for `patch`, with game-mode variants removed."""
    resp = requests.get(DDRAGON_CHAMPION_URL.format(patch=patch), timeout=15)
    resp.raise_for_status()
    raw = resp.json()["data"]
    return _filter_variants(raw)


def _filter_variants(raw: dict) -> dict:
    """Raises ValueError if a name collision doesn't have exactly one underscore-free key."""
    by_name: dict[str, list[str]] = {}
    for key, entry in raw.items():
        by_name.setdefault(entry["name"], []).append(key)

    filtered: dict = {}
    for name, keys in by_name.items():
        if len(keys) == 1:
            filtered[keys[0]] = raw[keys[0]]
            continue
        no_underscore = [k for k in keys if "_" not in k]
        if len(no_underscore) != 1:
            raise ValueError(
                f"Ambiguous variant group for name={name!r}: keys={keys!r}"
            )
        filtered[no_underscore[0]] = raw[no_underscore[0]]
    return filtered
