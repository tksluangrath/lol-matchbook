"""RetrievalIndex semantic check: a paraphrase of Ashe's ultimate should rank Ashe first.

Uses the Data Dragon per-champion endpoint, since champion.json has no spell text. Skips without network.
"""
import requests
import pytest

from app.retrieval.index import RetrievalIndex, champion_text

DDRAGON_DETAIL_URL = (
    "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion/{champ}.json"
)
PATCH = "16.15.1"

# Ashe plus distractors with different kits (including another marksman).
CHAMPIONS = ["Ashe", "Garen", "Lux", "Zed", "Jinx", "Leona"]

# Enchanted Crystal Arrow, paraphrased so this is a semantic match, not lexical.
QUERY = (
    "Which champion fires a giant arrow of ice in a straight line across "
    "the map that stuns the first enemy champion it hits, with a longer "
    "stun the farther it has traveled?"
)


@pytest.fixture(scope="module")
def champion_detail_data():
    session = requests.Session()
    data = {}
    try:
        for champ in CHAMPIONS:
            resp = session.get(
                DDRAGON_DETAIL_URL.format(patch=PATCH, champ=champ), timeout=15
            )
            resp.raise_for_status()
            data[champ] = resp.json()["data"][champ]
    except requests.RequestException as exc:
        pytest.skip(f"Data Dragon not reachable in this environment: {exc}")
    return data


def test_champion_text_includes_real_ability_text(champion_detail_data):
    text = champion_text(champion_detail_data["Ashe"])
    assert "Enchanted Crystal Arrow" in text
    assert "stun" in text.lower()


def test_nearest_neighbor_is_the_correct_champion(champion_detail_data):
    index = RetrievalIndex()
    index.build(champion_detail_data)

    results = index.query(QUERY, k=len(CHAMPIONS))
    top_champion, top_score = results[0]

    assert top_champion == "Ashe", f"expected Ashe on top, got ranking {results}"
    # Require a clear margin, not a near-tie.
    second_score = results[1][1]
    assert top_score - second_score > 0.05, (
        f"Ashe's margin over the next result was too thin: {results}"
    )


def test_unrelated_query_does_not_match_ashe(champion_detail_data):
    # Negative control: Garen's spin.
    index = RetrievalIndex()
    index.build(champion_detail_data)

    query = (
        "Which champion spins with their sword drawn, dealing damage to "
        "all nearby enemies repeatedly for several seconds, and deals more "
        "damage the lower the target's remaining health is?"
    )
    top_champion, _ = index.query(query, k=1)[0]
    assert top_champion == "Garen"
