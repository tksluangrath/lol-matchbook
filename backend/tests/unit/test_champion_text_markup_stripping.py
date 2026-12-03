"""champion_text() must strip Data Dragon markup, checked against live 16.15.1 data.

Kayn's passive contains `<font color='#8484fb'>Shadow Assassin</font>`, which used to leak into prompts.
"""
from __future__ import annotations

import re

import pytest
import requests

from app.retrieval.index import champion_text

DDRAGON_DETAIL_URL = (
    "https://ddragon.leagueoflegends.com/cdn/{patch}/data/en_US/champion/{champ}.json"
)
PATCH = "16.15.1"

# Kayn has the known leak; the others cover other tag types.
CHAMPIONS = ["Kayn", "Warwick", "Ahri", "Yasuo", "Velkoz"]

_TAG_RE = re.compile(r"<[^>]+>")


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


def test_kayn_passive_font_tags_stripped(champion_detail_data):
    # Tags go, the wrapped text stays.
    raw_desc = champion_detail_data["Kayn"]["passive"]["description"]
    assert "<font color='#8484fb'>Shadow Assassin</font>" in raw_desc, (
        "fixture assumption broken -- Data Dragon no longer contains the Kayn font tag"
    )

    text = champion_text(champion_detail_data["Kayn"])
    assert "<font" not in text
    assert "</font>" not in text
    assert "Shadow Assassin" in text


@pytest.mark.parametrize("champ", CHAMPIONS)
def test_no_html_like_tags_survive_for_any_fetched_champion(champion_detail_data, champ):
    text = champion_text(champion_detail_data[champ])
    assert not _TAG_RE.findall(text), (
        f"{champ}: markup survived stripping: {_TAG_RE.findall(text)}"
    )


def test_known_markup_vocabulary_is_all_stripped(champion_detail_data):
    # Guards against passing vacuously on already-clean data.
    known_tags = {
        "font", "br", "status", "scaleAP", "scaleAD", "scaleArmor",
        "scaleMana", "keywordMajor", "keywordName", "spellName",
        "spellActive", "spellPassive", "healing", "hold", "magicDamage",
        "physicalDamage", "trueDamage", "recast", "speed", "tap",
        "factionIonia1",
    }
    raw_blobs = []
    for champ_data in champion_detail_data.values():
        raw_blobs.append(champ_data.get("blurb", ""))
        passive = champ_data.get("passive")
        if passive:
            raw_blobs.append(passive.get("description", ""))
        for spell in champ_data.get("spells", []):
            raw_blobs.append(spell.get("description", ""))
            raw_blobs.append(spell.get("tooltip", ""))
    raw_text = "\n".join(raw_blobs)
    tags_actually_present = {
        m.strip("</ ").split()[0] for m in _TAG_RE.findall(raw_text)
    }

    assert known_tags & tags_actually_present, (
        "none of the expected markup tags were present -- inventory may be stale for this patch"
    )

    for champ_data in champion_detail_data.values():
        text = champion_text(champ_data)
        assert not _TAG_RE.findall(text)
