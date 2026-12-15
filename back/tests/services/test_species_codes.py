"""Bat species tags as taxonomy codes (sonari#156)."""

import datetime
import uuid

import pytest
from httpx import AsyncClient
from soundevent import data
from sqlalchemy import Connection, create_engine, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api, models, schemas
from sonari.services.sound_event_history import confidence_for
from sonari.services.species_codes import convert_species_tags, species_tag_code
from sonari.utils.species_catalog import scientific_name

_TABLES = [
    "user",
    "tag_group",
    "species",
    "tag",
    "annotation_project",
    "annotation_task",
    "postprocess_revision",
    "sound_event_annotation",
    "sound_event_annotation_tag",
    "annotation_task_tag",
    "tag_preset",
    "tag_preset_tag",
    "call_level_job",
]
_NOW = datetime.datetime(2026, 12, 15, tzinfo=datetime.timezone.utc)
_MODEL = uuid.UUID(int=1)
_HUMAN = uuid.UUID(int=2)

Tag = models.Tag.__table__
SeaTag = models.SoundEventAnnotationTag.__table__
TaskTag = models.AnnotationTaskTag.__table__
PresetTag = models.TagPresetTag.__table__


@pytest.fixture
def conn():
    """A database of its own: the conversion touches every tag, the shared test database has others."""
    engine = create_engine("sqlite://")
    metadata = models.Base.metadata
    metadata.create_all(engine, tables=[metadata.tables[name] for name in _TABLES])
    with engine.connect() as connection:
        _fill(connection)
        yield connection
    engine.dispose()


def _fill(conn: Connection) -> None:
    for user_id, name in ((_MODEL, "yolobat"), (_HUMAN, "reviewer")):
        conn.execute(
            insert(models.User.__table__).values(
                id=user_id,
                username=name,
                email=f"{name}@example.org",
                hashed_password="",
                is_active=True,
                is_superuser=False,
                is_verified=True,
                created_on=_NOW,
            )
        )
    conn.execute(
        insert(models.AnnotationProject.__table__).values(
            id=1, name="Station A", description="", is_guided_tour=False, tag_scope="auto", created_on=_NOW
        )
    )
    conn.execute(
        insert(models.AnnotationTask.__table__).values(
            id=1, annotation_project_id=1, recording_id=1, start_time=0, end_time=1, created_on=_NOW
        )
    )
    for event_id in (1, 2):
        conn.execute(
            insert(models.SoundEventAnnotation.__table__).values(
                id=event_id,
                annotation_task_id=1,
                recording_id=1,
                geometry_type="BoundingBox",
                geometry=data.BoundingBox(coordinates=[0, 0, 1, 1]),
                created_on=_NOW,
            )
        )
    conn.commit()


def _tag(conn: Connection, value: str, key: str = "species", **columns) -> int:
    return conn.execute(
        insert(Tag).values(key=key, value=value, created_on=_NOW, **columns).returning(Tag.c.id)
    ).scalar_one()


def _link(conn: Connection, event_id: int, tag_id: int, user_id, **columns) -> None:
    conn.execute(
        insert(SeaTag).values(
            sound_event_annotation_id=event_id, tag_id=tag_id, created_by_id=user_id, created_on=_NOW, **columns
        )
    )


def _links(conn: Connection) -> list[tuple]:
    return sorted(
        conn.execute(
            select(
                SeaTag.c.sound_event_annotation_id,
                Tag.c.value,
                SeaTag.c.created_by_id,
                SeaTag.c.source_class,
                SeaTag.c.confidence,
            ).join(Tag, Tag.c.id == SeaTag.c.tag_id)
        ).all(),
        key=lambda row: (row[0], row[1], str(row[2]), row[3] or ""),
    )


def _species_values(conn: Connection) -> list[str]:
    return sorted(conn.execute(select(Tag.c.value).where(Tag.c.key == "species")).scalars())


def test_species_tag_code():
    assert species_tag_code("Ppip") == "Ppip"
    assert species_tag_code("pipistrellus PIPISTRELLUS") == "Ppip"
    assert species_tag_code("Zwergfledermaus") == "Ppip"
    assert species_tag_code("Common Pipistrelle") == "Ppip"
    # Misspellings Sonari keeps as aliases (catalogs/bats_sonari.json)
    assert species_tag_code("Barbastellus barbastellus") == "Bbar"
    assert species_tag_code("Eptesicus nilsonii") == "Enil"
    # Acoustic groups: Myotini is Myotis only, the others span several genera
    assert species_tag_code("Myotini") == "Myotis"
    assert species_tag_code("Nyctaloid") is None
    assert species_tag_code("Pipistrelloid") is None
    # Not bats
    assert species_tag_code("Turdus merula") is None
    assert species_tag_code("social-call") is None


def test_names_misspellings_and_groups_become_codes(conn: Connection):
    scientific = _tag(conn, "Pipistrellus pipistrellus", shortcut="1")
    german = _tag(conn, "Zwergfledermaus")
    misspelled = _tag(conn, "Barbastellus barbastellus")
    myotini = _tag(conn, "Myotini")
    nyctaloid = _tag(conn, "Nyctaloid")
    bird = _tag(conn, "Turdus merula")
    unknown = _tag(conn, "Fledermaus unbestimmt")
    code = _tag(conn, "Ppyg")
    group = _tag(conn, "Pipistrelloid", key="group")

    # Model detector link on both spellings: an exact duplicate once merged.
    _link(conn, 1, scientific, _MODEL, source_class="detector", confidence=0.9)
    _link(conn, 1, german, _MODEL, source_class="detector", confidence=0.8)
    # Same tag from another stage and from a human: kept.
    _link(conn, 1, german, _MODEL, source_class="species_list", confidence=0.7)
    _link(conn, 1, german, _HUMAN)
    _link(conn, 2, misspelled, _HUMAN)
    _link(conn, 2, myotini, _MODEL)
    _link(conn, 2, nyctaloid, _MODEL)
    _link(conn, 2, bird, _HUMAN)
    _link(conn, 2, unknown, _HUMAN)
    _link(conn, 2, code, _MODEL)
    _link(conn, 2, group, _HUMAN)
    conn.execute(insert(TaskTag).values(annotation_task_id=1, tag_id=german, created_by_id=_HUMAN, created_on=_NOW))
    conn.execute(insert(models.TagPreset.__table__).values(id=1, name="Bats", description="", created_on=_NOW))
    conn.execute(insert(PresetTag).values(tag_preset_id=1, tag_id=german, created_on=_NOW))
    conn.commit()

    report = convert_species_tags(conn)
    conn.commit()

    assert [(use.value, code) for use, code in report.renamed] == [
        ("Barbastellus barbastellus", "Bbar"),
        ("Myotini", "Myotis"),
        ("Pipistrellus pipistrellus", "Ppip"),
    ]
    assert [(use.value, code) for use, code in report.merged] == [("Zwergfledermaus", "Ppip")]
    assert (report.links_moved, report.duplicates_removed) == (3, 1)
    assert [use.value for use in report.codes] == ["Ppyg"]
    assert [use.value for use in report.kept] == ["Nyctaloid", "Turdus merula"]
    assert [(use.value, use.event_links, use.projects) for use in report.unmatched] == [
        ("Fledermaus unbestimmt", 1, ["Station A"])
    ]
    assert [use.value for use in report.groups] == ["Pipistrelloid"]

    assert _species_values(conn) == [
        "Bbar",
        "Fledermaus unbestimmt",
        "Myotis",
        "Nyctaloid",
        "Ppip",
        "Ppyg",
        "Turdus merula",
    ]
    # The renamed tag keeps its id and shortcut; the merged one is gone.
    ppip = conn.execute(select(Tag.c.id, Tag.c.shortcut).where(Tag.c.value == "Ppip")).one()
    assert tuple(ppip) == (scientific, "1")
    assert conn.execute(select(Tag.c.id).where(Tag.c.id == german)).first() is None
    # Each link keeps its author, stage and confidence; the duplicate kept the older link.
    assert [row for row in _links(conn) if row[0] == 1] == [
        (1, "Ppip", _MODEL, "detector", 0.9),
        (1, "Ppip", _MODEL, "species_list", 0.7),
        (1, "Ppip", _HUMAN, None, None),
    ]
    assert conn.execute(select(TaskTag.c.tag_id)).scalars().all() == [scientific]
    assert conn.execute(select(PresetTag.c.tag_id)).scalars().all() == [scientific]
    assert "Fledermaus unbestimmt" in report.format()

    again = convert_species_tags(conn)
    assert not again.changed
    assert [use.value for use in again.unmatched] == ["Fledermaus unbestimmt"]


def test_names_merge_into_an_existing_code_tag(conn: Connection):
    code = _tag(conn, "Ppip")
    name = _tag(conn, "Pipistrellus pipistrellus", group_id=None)
    _link(conn, 1, code, _MODEL, source_class="detector")
    _link(conn, 1, name, _MODEL, source_class="detector")
    _link(conn, 2, name, _HUMAN)
    conn.commit()

    report = convert_species_tags(conn)
    conn.commit()

    assert report.renamed == []
    assert [(use.value, code) for use, code in report.merged] == [("Pipistrellus pipistrellus", "Ppip")]
    assert _species_values(conn) == ["Ppip"]
    assert [(row[0], row[1], row[2]) for row in _links(conn)] == [(1, "Ppip", _MODEL), (2, "Ppip", _HUMAN)]


def test_combined_names_become_the_aggregate_and_single_species_keep_their_code(conn: Connection):
    """D4 (backend#48): combined names and aliases become the aggregate; a tag naming one
    species gets that species' code and is never folded into an aggregate."""
    values = {
        "Plecotus auritus/austriacus": "Plecotus",
        "Myotis mystacinus/brandtii": "Mmys-complex",
        "Mbart": "Mmys-complex",
        "Plecotus auritus": "Paur",
        "Plecotus austriacus": "Paus",
        "Myotis brandtii": "Mbra",
        "Myotis mystacinus": "Mmys",
        "Myotis davidii": "Mdav",
    }
    for event_id, value in enumerate(values, start=1):
        _link(conn, 1 + event_id % 2, _tag(conn, value), _HUMAN)
    conn.commit()

    report = convert_species_tags(conn)
    conn.commit()

    converted = {use.value: code for use, code in [*report.renamed, *report.merged]}
    assert converted == values
    assert _species_values(conn) == ["Mbra", "Mdav", "Mmys", "Mmys-complex", "Paur", "Paus", "Plecotus"]


def test_a_dry_run_writes_nothing(conn: Connection):
    tag = _tag(conn, "Zwergfledermaus")
    _link(conn, 1, tag, _HUMAN)
    conn.commit()

    report = convert_species_tags(conn, dry_run=True)
    conn.rollback()

    assert [(use.value, code) for use, code in report.renamed] == [("Zwergfledermaus", "Ppip")]
    assert "would be renamed" in report.format()
    assert _species_values(conn) == ["Zwergfledermaus"]


def test_exports_write_scientific_names():
    from sonari.exports.constants import resolve_probat_species  # importing sonari.exports first is circular

    assert scientific_name("Ppip") == "Pipistrellus pipistrellus"
    assert scientific_name("Mmys-complex") == "Myotis mystacinus/brandtii/davidii"
    assert scientific_name("Turdus merula") == "Turdus merula"
    assert scientific_name("no_tag") == "no_tag"
    assert resolve_probat_species("Ppip") == "Ppip"
    assert resolve_probat_species("Mbra") == "Mbart"
    assert resolve_probat_species("Paur") == "Plecotus"
    assert resolve_probat_species("Enil") == "Enil"
    assert resolve_probat_species("Ppip", group_species=True) == "Pipistrellus"
    assert resolve_probat_species("Hsav") == "Hypsugo savii"


def test_confidence_of_a_code_from_an_older_feature_name():
    features = {"detection_confidence:Pipistrellus pipistrellus": 0.8, "detection_confidence": 0.5}
    assert confidence_for(features, "Ppip") == 0.8
    assert confidence_for(features, "Ppyg") == 0.5
    assert confidence_for({"species_confidence:Ppip": 0.7}, "Ppip") == 0.7


@pytest.mark.asyncio
async def test_new_species_tags_store_the_code(db_session: AsyncSession, test_user):
    user = schemas.SimpleUser.model_validate(test_user)
    tag = await api.tags.get_or_create(db_session, "species", "Zwergfledermaus", user)
    again = await api.tags.get_or_create(db_session, "species", "Pipistrellus pipistrellus", user)
    other = await api.tags.get_or_create(db_session, "type", "Zwergfledermaus", user)
    await db_session.commit()

    assert (tag.key, tag.value) == ("species", "Ppip")
    assert again.id == tag.id
    assert other.value == "Zwergfledermaus"


@pytest.mark.asyncio
async def test_search_finds_a_species_tag_by_any_name(auth_client: AsyncClient, db_session: AsyncSession, test_user):
    # The species row as the catalog sync on startup leaves it. Not the sync itself: it
    # links and groups every tag of the shared test database.
    species = await db_session.scalar(
        select(models.Species).where(models.Species.scientific_name == "Pipistrellus pygmaeus")
    )
    if species is None:
        species = models.Species(scientific_name="Pipistrellus pygmaeus")
        db_session.add(species)
    species.code, species.name_de, species.name_en = "Ppyg", "Mückenfledermaus", "Soprano Pipistrelle"
    await db_session.flush()
    tag = await api.tags.get_or_create(db_session, "species", "Ppyg", schemas.SimpleUser.model_validate(test_user))
    await db_session.execute(update(models.Tag).where(models.Tag.id == tag.id).values(species_id=species.id))
    await db_session.commit()

    for term in ("Ppyg", "pygmaeus", "Mückenfledermaus", "Soprano"):
        response = await auth_client.get("/api/v1/tags/", params={"search": term, "limit": 100})
        assert response.status_code == 200, response.text
        values = [(t["key"], t["value"]) for t in response.json()["items"]]
        assert ("species", "Ppyg") in values, term


@pytest.mark.asyncio
async def test_bat_species_names(auth_client: AsyncClient):
    response = await auth_client.get("/api/v1/tags/species/names/")
    assert response.status_code == 200, response.text
    names = {entry["code"]: entry for entry in response.json()}
    assert names["Ppip"] == {
        "code": "Ppip",
        "scientific": "Pipistrellus pipistrellus",
        "de": "Zwergfledermaus",
        "en": "Common Pipistrelle",
    }
    assert names["Mmys-complex"]["de"] == ""
    assert "Myotini" not in names


@pytest.mark.asyncio
async def test_users_choose_how_species_are_shown(auth_client: AsyncClient):
    response = await auth_client.get("/api/v1/auth/me")
    assert response.json()["species_display"] == "scientific"

    try:
        response = await auth_client.patch("/api/v1/auth/me", json={"species_display": "de"})
        assert response.status_code == 200, response.text
        assert response.json()["species_display"] == "de"

        response = await auth_client.patch("/api/v1/auth/me", json={"species_display": "latin"})
        assert response.status_code == 422
    finally:
        await auth_client.patch("/api/v1/auth/me", json={"species_display": "scientific"})


@pytest.mark.asyncio
async def test_merging_tags_keeps_a_models_links_from_two_stages(db_session: AsyncSession, test_annotation_task):
    model = await db_session.scalar(select(models.User).where(models.User.username == "yolobat"))
    user = schemas.SimpleUser.model_validate(model)
    event = await api.sound_event_annotations.create(
        db_session,
        annotation_task=test_annotation_task,
        geometry=data.BoundingBox(coordinates=[0.1, 100.0, 0.2, 500.0]),
        created_by=user,
    )
    key = f"merge-{uuid.uuid4().hex[:8]}"
    target = await api.tags.create(db_session, key, "a", user)
    source = await api.tags.create(db_session, key, "b", user)
    for tag, stage in ((target, "detector"), (source, "species_list"), (source, "detector")):
        await db_session.execute(
            insert(models.SoundEventAnnotationTag).values(
                sound_event_annotation_id=event.id,
                tag_id=tag.id,
                created_by_id=model.id,
                source_class=stage,
                created_on=_NOW,
            )
        )
    await db_session.commit()

    result = await api.tag_management.merge_tags(db_session, [source.id], target.id)
    await db_session.commit()

    assert (result.sound_event_tags_moved, result.duplicates_removed) == (1, 1)
    stages = await db_session.scalars(
        select(models.SoundEventAnnotationTag.source_class).where(
            models.SoundEventAnnotationTag.sound_event_annotation_id == event.id
        )
    )
    assert sorted(stages) == ["detector", "species_list"]
