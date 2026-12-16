"""Tag search by any species name, and despite typos (sonari#160).

The cases in ``RULES`` are the same as in ``front/src/utils/tagSearch.test.ts``: the
server and the browser pickers match by the same rules.
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api
from sonari.utils.tag_search import Tier, best_match, fold, match_tier, matching_species_names

RULES = [
    # (search, name, tier or None)
    ("amsel", "Amsel", Tier.EXACT),
    ("Turdus merula", "turdus  merula", Tier.EXACT),
    ("zwerg", "Zwergfledermaus", Tier.PREFIX),
    ("merula", "Turdus merula", Tier.WORD),
    ("fleder", "Zwergfledermaus", Tier.INSIDE),
    ("nathusii pipistrellus", "Pipistrellus nathusii", Tier.WORDS),
    ("zwergfeldermaus", "Zwergfledermaus", Tier.TYPO),
    ("mopsfledermasu", "Mopsfledermaus", Tier.TYPO),
    ("tudrus", "Turdus merula", Tier.TYPO),
    ("barbastelus", "Barbastella barbastellus", Tier.TYPO),
    ("mause", "Mäuse", Tier.EXACT),
    ("grosser abendsegler", "Großer Abendsegler", Tier.EXACT),
    ("ppip", "Ppip", Tier.EXACT),
    ("mmys", "Mmys-complex", Tier.PREFIX),
    # Short searches: no match inside a word, no typos.
    ("ms", "Amsel", None),
    ("am", "Amsel", Tier.PREFIX),
    ("amsl", "Amsel", Tier.TYPO),
    ("ams", "Wasseramsel", Tier.INSIDE),
    ("asm", "Amsel", None),
    ("abc", "Amsel", None),
    ("zwergfledermaus", "Mopsfledermaus", None),
]


@pytest.mark.parametrize(("search", "name", "tier"), RULES)
def test_rules(search: str, name: str, tier: Tier | None):
    assert match_tier(fold(search), fold(name)) == tier


def test_best_match_names_the_name_that_matched():
    assert best_match("Amsel", ["Turdus merula", "Amsel", "Blackbird"]) == (Tier.EXACT, "Amsel")
    assert best_match("blackbrd", ["Turdus merula", "Amsel", "Blackbird"]) == (Tier.TYPO, "Blackbird")
    assert best_match("xyz", ["Amsel"]) is None


@pytest.mark.parametrize(
    ("search", "name"),
    [
        ("Amsel", "turdus merula"),  # German finds the scientific name's species
        ("Turdus merula", "amsel"),
        ("Ppip", "zwergfledermaus"),  # code
        ("Barbastellus barbastellus", "bbar"),  # catalog alias (old spelling)
        ("Zwergfeldermaus", "pipistrellus pipistrellus"),  # one-letter typo
        ("pipistrellus Zwerg", None),
    ],
)
def test_catalog_names_found(search: str, name: str | None):
    matches = matching_species_names(search)
    if name is not None:
        # Every name of a matched species is in species_name, so the species is found.
        assert matches, search
    assert all(isinstance(tier, Tier) for tier in matches.values())


@pytest.fixture
async def catalog(db_session: AsyncSession) -> None:
    """Sync the species and their names, as on startup."""
    await api.species_catalog.sync_species_catalog(db_session)
    await db_session.commit()


async def _tag(client: AsyncClient, key: str, value: str) -> dict:
    response = await client.post("/api/v1/tags/", json={"key": key, "value": value})
    assert response.status_code == 200, response.text
    return response.json()


async def _search(client: AsyncClient, search: str, key: str) -> list[str]:
    response = await client.get("/api/v1/tags/", params={"search": search, "limit": 500})
    assert response.status_code == 200, response.text
    return [t["value"] for t in response.json()["items"] if t["key"] == key]


@pytest.mark.asyncio
async def test_tag_search_finds_species_by_any_name_best_first(auth_client: AsyncClient, catalog):
    key = f"species_{uuid.uuid4().hex[:8]}"
    await _tag(auth_client, key, "Amsel")
    await _tag(auth_client, key, "Turdus merula")
    await _tag(auth_client, key, "Wasseramsel")
    await _tag(auth_client, key, "Ppip")
    await _tag(auth_client, key, "Barbastellus barbastellus")

    # German name: the exact tag first, the Latin tag of the same species next, then inside a word.
    assert await _search(auth_client, "Amsel", key) == ["Amsel", "Turdus merula", "Wasseramsel"]
    assert await _search(auth_client, "merula", key) == ["Turdus merula", "Amsel"]
    # Code, German and English name of a bat; a typo; another word order.
    for search in ("Ppip", "Zwergfledermaus", "Common Pipistrelle", "Zwergfeldermaus", "pipistrellus pipistrellus"):
        assert "Ppip" in await _search(auth_client, search, key), search
    # An old misspelling is a catalog alias of Bbar, so its tag is found by the right name.
    assert await _search(auth_client, "Mopsfledermaus", key) == ["Barbastellus barbastellus"]
    # Two letters don't match inside a word.
    assert await _search(auth_client, "ms", key) == []


@pytest.mark.asyncio
async def test_tags_page_search_uses_the_same_rules(auth_client: AsyncClient, catalog):
    key = f"species_{uuid.uuid4().hex[:8]}"
    await _tag(auth_client, key, "Amsel")
    await _tag(auth_client, key, "Turdus merula")
    response = await auth_client.get("/api/v1/tags/manage/", params={"search": "Amsle", "limit": 500})
    assert response.status_code == 200, response.text
    values = [t["value"] for t in response.json()["items"] if t["key"] == key]
    assert values == ["Amsel", "Turdus merula"]


@pytest.mark.asyncio
async def test_search_names_list_every_name_of_every_species(auth_client: AsyncClient):
    response = await auth_client.get("/api/v1/tags/species/search_names/")
    assert response.status_code == 200, response.text
    by_first = {names[0]: names for names in response.json()}
    assert by_first["Turdus merula"][:2] == ["Turdus merula", "Amsel"]
    assert {"Bbar", "Mopsfledermaus", "Barbastellus barbastellus"} <= set(by_first["Barbastella barbastellus"])
