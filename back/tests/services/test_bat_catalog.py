"""The bat part of the species catalog is generated from the bat taxonomy (sonari#155)."""

import json

from sonari.cli import generate_bat_catalog as gen
from sonari.services.detector_taxonomy import BAT_CALL_TYPES
from sonari.utils import bat_groups
from sonari.utils.species_catalog import load_catalog, load_catalog_document

# Classes of the 28-class model that Sonari's hand-made copy lacked.
NEW_CLASSES = {"Pkuh", "Hsav", "Tten", "Nlas", "Rmeh", "Rbla", "Reur", "Mcap", "Msch"}


def test_species_json_matches_the_taxonomy_copy():
    """Fails when species.json was edited by hand or not regenerated after a taxonomy update."""
    current = gen.CATALOG_PATH.read_text(encoding="utf-8")
    version = json.loads(current)["taxonomies"]["bats"]["version"]
    assert gen.dump(gen.generate(json.loads(current), version)) == current


def test_taxonomy_copy_is_the_version_it_claims():
    """The copy is byte-exact: its git blob id is the one tsmodels has for that version."""
    bats = load_catalog_document()["taxonomies"]["bats"]
    data = gen.taxonomy_path(bats["version"]).read_bytes()
    assert gen.git_blob_sha(data) == bats["git_blob"]
    assert bats["version"] == gen.latest_version()


def test_bat_entries_cover_the_model_classes():
    bats = {e["code"]: e for e in load_catalog() if e["group"] == "Bat" and e.get("code")}
    assert NEW_CLASSES <= set(bats)
    for code in NEW_CLASSES:
        assert bats[code]["de"] and bats[code]["en"]
    # Aggregates carry their members and no German or English name.
    assert bats["Mmys-complex"]["members"] == ["Mmys", "Mbra", "Mdav"]
    assert bats["Mmys-complex"]["de"] == ""
    assert "Mbart" in bats["Mmys-complex"]["aliases"]


def test_old_names_still_resolve():
    """Names stored tags use but the taxonomy doesn't list come from bats_sonari.json."""
    by_name = {name: e["scientific"] for e in load_catalog() for name in [e["scientific"], *e["aliases"]]}
    assert by_name["Barbastellus barbastellus"] == "Barbastella barbastellus"
    assert by_name["Eptesicus nilsonii"] == "Eptesicus nilssonii"
    assert by_name["Myotis spec."] == "Myotis"
    assert by_name["Nyctaloid"] == "Nyctaloid"


def test_overlay_aliases_must_name_taxonomy_codes():
    taxonomy = {"taxa": {"Ppip": {"scientific": "Pipistrellus pipistrellus"}}}
    try:
        gen.build_bat_entries(taxonomy, {"aliases": {"Xxxx": ["foo"]}})
    except ValueError as error:
        assert "Xxxx" in str(error)
    else:
        raise AssertionError("an unknown code in bats_sonari.json must fail")


def test_groups_are_genus_labels():
    assert bat_groups.replaceable_bat_groups() == ("Myotis", "Nyctalus", "Pipistrellus", "Plecotus", "Rhinolophus")
    assert bat_groups.bat_group_of("Myotis daubentonii") == "Myotis"
    assert bat_groups.bat_group_of("Mmys-complex") == "Myotis"
    assert bat_groups.bat_group_of("Plecotus auritus/austriacus") == "Plecotus"
    assert bat_groups.bat_group_of("Ppip") == "Pipistrellus"
    assert bat_groups.bat_group_of("Pipistrellus nathusii/kuhlii") == "Pipistrellus"
    # No genus label: the value stays as it is.
    assert bat_groups.bat_group_of("Eptesicus serotinus") == "Eptesicus serotinus"
    assert bat_groups.bat_group_of("Eser-complex") == "Eser-complex"
    assert bat_groups.bat_group_of("Hypsugo savii") == "Hypsugo savii"


def test_call_types_come_from_the_taxonomy():
    assert BAT_CALL_TYPES == {"echo", "feeding-buzz", "social-call", "burst"}
