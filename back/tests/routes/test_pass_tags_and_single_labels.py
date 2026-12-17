"""Pass bookkeeping tags stay ecohub's; a box holds one species and one type (sonari#164)."""

import datetime
import uuid
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api, models, schemas
from sonari.services.pass_tags import is_internal_tag

SeaTag = models.SoundEventAnnotationTag
BULK = "/api/v1/annotation_tasks/bulk/sound_event_tags/replace/"
TAGS = "/api/v1/sound_event_annotations/detail/tags/"


async def _tag(session: AsyncSession, key: str, value: str | None = None) -> schemas.Tag:
    admin = (await session.execute(select(models.User).where(models.User.username == "admin"))).scalar_one()
    tag = await api.tags.get_or_create(
        session, key, value or f"v{uuid.uuid4().hex[:8]}", schemas.SimpleUser.model_validate(admin)
    )
    await session.commit()
    return tag


async def _event(client: AsyncClient, task: schemas.AnnotationTask, *tags: schemas.Tag) -> int:
    response = await client.post(
        "/api/v1/sound_event_annotations/",
        params={"annotation_task_id": task.id},
        json={
            "geometry": {"type": "TimeInterval", "coordinates": [0.1, 0.2]},
            "tags": [{"key": tag.key, "value": tag.value} for tag in tags],
        },
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


async def _model_link(session: AsyncSession, event_id: int, tag: schemas.Tag) -> None:
    model = (await session.execute(select(models.User).where(models.User.username == "yolobat"))).scalar_one()
    await session.execute(
        insert(SeaTag).values(
            sound_event_annotation_id=event_id,
            tag_id=tag.id,
            created_by_id=model.id,
            source_class="passes",
            created_on=datetime.datetime.now(datetime.timezone.utc),
        )
    )
    await session.commit()


async def _raw_tags(session: AsyncSession, event_id: int) -> set[tuple[str, str]]:
    rows = await session.execute(
        select(models.Tag.key, models.Tag.value)
        .join(SeaTag, SeaTag.tag_id == models.Tag.id)
        .where(SeaTag.sound_event_annotation_id == event_id, SeaTag.source_class.is_distinct_from("rejected"))
    )
    return {tuple(row) for row in rows.all()}


def _of_key(tags: set[tuple[str, str]], key: str) -> set[str]:
    return {value for tag_key, value in tags if tag_key == key}


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["species", "type"])
async def test_a_second_label_of_a_key_replaces_the_first(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, key: str
):
    first, second, note_a, note_b = (
        await _tag(db_session, key),
        await _tag(db_session, key),
        await _tag(db_session, "note"),
        await _tag(db_session, "note"),
    )
    event_id = await _event(auth_client, test_annotation_task, first, note_a)

    for tag in (second, note_b):
        response = await auth_client.post(
            TAGS, params={"sound_event_annotation_id": event_id, "key": tag.key, "value": tag.value}
        )
        assert response.status_code == 200, response.text

    tags = await _raw_tags(db_session, event_id)
    assert _of_key(tags, key) == {second.value}
    # Other keys may hold several labels.
    assert _of_key(tags, "note") == {note_a.value, note_b.value}
    shown = {(t["key"], t["value"]) for t in response.json()["tags"]}
    assert (key, first.value) not in shown


@pytest.mark.asyncio
async def test_a_box_created_with_two_species_keeps_the_last(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task
):
    first, second = await _tag(db_session, "species"), await _tag(db_session, "species")
    event_id = await _event(auth_client, test_annotation_task, first, second)
    assert _of_key(await _raw_tags(db_session, event_id), "species") == {second.value}


@pytest.mark.asyncio
async def test_people_cannot_change_pass_bookkeeping(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task
):
    species = await _tag(db_session, "species")
    event_id = await _event(auth_client, test_annotation_task, species)
    pass_tag = await _tag(db_session, "pass", "p1")
    tracked = await _tag(db_session, "pass_state", "tracked")
    await _model_link(db_session, event_id, pass_tag)
    await _model_link(db_session, event_id, tracked)
    other_pass = await _tag(db_session, "pass", "p2")

    for method, tag in (("post", other_pass), ("delete", pass_tag), ("delete", tracked), ("post", tracked)):
        response = await getattr(auth_client, method)(
            TAGS, params={"sound_event_annotation_id": event_id, "key": tag.key, "value": tag.value}
        )
        assert response.status_code == 400, (method, tag.key, response.text)

    tags = await _raw_tags(db_session, event_id)
    assert ("pass", "p1") in tags and ("pass_state", "tracked") in tags
    assert ("pass", "p2") not in tags


@pytest.mark.asyncio
async def test_feeding_buzz_and_social_call_stay_ordinary_labels(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task
):
    event_id = await _event(auth_client, test_annotation_task, await _tag(db_session, "species"))
    buzz = await _tag(db_session, "pass_state", "buzz")
    params = {"sound_event_annotation_id": event_id, "key": buzz.key, "value": buzz.value}

    assert (await auth_client.post(TAGS, params=params)).status_code == 200
    assert ("pass_state", "buzz") in await _raw_tags(db_session, event_id)
    assert (await auth_client.delete(TAGS, params=params)).status_code == 200
    assert ("pass_state", "buzz") not in await _raw_tags(db_session, event_id)


@pytest.mark.asyncio
async def test_bulk_add_replaces_the_species_and_leaves_passes(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, test_annotation_project
):
    old, new = await _tag(db_session, "species"), await _tag(db_session, "species")
    event_id = await _event(auth_client, test_annotation_task, old)
    pass_tag = await _tag(db_session, "pass", "p1")
    await _model_link(db_session, event_id, pass_tag)

    response = await auth_client.post(
        BULK,
        params={"annotation_project__eq": test_annotation_project.id},
        json={"annotation_task_ids": [test_annotation_task.id], "new_tag": {"key": "species", "value": new.value}},
    )
    assert response.status_code == 200, response.text
    tags = await _raw_tags(db_session, event_id)
    assert _of_key(tags, "species") == {new.value}
    assert ("pass", "p1") in tags

    # Replacing all labels keeps the pass bookkeeping too.
    other = await _tag(db_session, "species")
    response = await auth_client.post(
        BULK,
        params={"annotation_project__eq": test_annotation_project.id},
        json={
            "annotation_task_ids": [test_annotation_task.id],
            "replace_all": True,
            "new_tag": {"key": "species", "value": other.value},
        },
    )
    assert response.status_code == 200, response.text
    tags = await _raw_tags(db_session, event_id)
    assert _of_key(tags, "species") == {other.value}
    assert ("pass", "p1") in tags


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"new_tag": {"key": "pass", "value": "p9"}},
        {"old_tag": {"key": "pass_state", "value": "tracked"}, "new_tag": {"key": "species", "value": "Ppip"}},
    ],
)
async def test_bulk_refuses_pass_bookkeeping(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, test_annotation_project, body
):
    await _tag(db_session, "pass_state", "tracked")
    response = await auth_client.post(
        BULK,
        params={"annotation_project__eq": test_annotation_project.id},
        json={"annotation_task_ids": [test_annotation_task.id], **body},
    )
    assert response.status_code == 400, response.text


@pytest.mark.asyncio
async def test_bulk_delete_by_a_pass_tag_is_refused(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, test_annotation_project
):
    await _tag(db_session, "pass", "p1")
    response = await auth_client.post(
        "/api/v1/annotation_tasks/bulk/sound_events/delete/",
        params={"annotation_project__eq": test_annotation_project.id},
        json={"annotation_task_ids": [test_annotation_task.id], "tag": {"key": "pass", "value": "p1"}},
    )
    assert response.status_code == 400, response.text


def test_exports_leave_out_pass_bookkeeping():
    from sonari.exports.utils.tag_utils import exported_tags

    tags = [
        SimpleNamespace(key="species", value="Ppip"),
        SimpleNamespace(key="pass", value="p1"),
        SimpleNamespace(key="pass_state", value="tracked"),
        SimpleNamespace(key="pass_state", value="buzz"),
    ]
    assert [(t.key, t.value) for t in exported_tags(tags)] == [("species", "Ppip"), ("pass_state", "buzz")]
    assert is_internal_tag("pass", "anything") and not is_internal_tag("pass_state", "social_unassigned")


@pytest.mark.asyncio
async def test_tag_lists_leave_out_pass_bookkeeping(auth_client: AsyncClient, db_session: AsyncSession):
    marker = uuid.uuid4().hex[:6]
    await _tag(db_session, "pass", f"p{marker}")
    await _tag(db_session, "pass_state", "tracked")
    buzz = await _tag(db_session, "pass_state", "buzz")

    listed = await auth_client.get("/api/v1/tags/", params={"limit": 1000})
    assert listed.status_code == 200, listed.text
    pairs = {(t["key"], t["value"]) for t in listed.json()["items"]}
    assert ("pass_state", "buzz") in pairs or listed.json()["total"] > 1000
    assert not any(key == "pass" for key, _ in pairs)
    assert ("pass_state", "tracked") not in pairs

    managed = await auth_client.get("/api/v1/tags/manage/", params={"search": marker})
    assert managed.status_code == 200, managed.text
    assert managed.json()["items"] == []
    managed = await auth_client.get("/api/v1/tags/manage/", params={"search": buzz.value, "limit": 100})
    assert any(t["key"] == "pass_state" for t in managed.json()["items"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bounds, counted",
    [({"eq": 1}, True), ({"eq": 3}, False), ({"ge": 2}, False), ({"le": 1}, True), ({"gt": 0}, True)],
)
async def test_tag_count_filters_leave_out_pass_bookkeeping(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, test_annotation_project, bounds, counted
):
    """Species, pass id and tracked state on a box count as one tag in the Bat passes stage."""
    event_id = await _event(auth_client, test_annotation_task, await _tag(db_session, "species"))
    await _model_link(db_session, event_id, await _tag(db_session, "pass", f"p{uuid.uuid4().hex[:6]}"))
    await _model_link(db_session, event_id, await _tag(db_session, "pass_state", "tracked"))

    params = {f"sound_event_annotation_tag_count__{op}": m for op, m in bounds.items()}
    response = await auth_client.get(
        "/api/v1/annotation_tasks/",
        params={"annotation_project__eq": test_annotation_project.id, "stage": "passes", "limit": 100, **params},
    )
    assert response.status_code == 200, response.text
    found = {task["id"] for task in response.json()["items"]}
    assert (test_annotation_task.id in found) is counted, bounds


@pytest.mark.asyncio
async def test_boxes_of_older_projects_with_several_species_keep_working(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task, test_annotation_project
):
    """Projects from before sonari#164 may have boxes with several species."""
    a, b, c = [await _tag(db_session, "species") for _ in range(3)]
    event_id = await _event(auth_client, test_annotation_task)
    admin = (await db_session.execute(select(models.User).where(models.User.username == "admin"))).scalar_one()
    for tag in (a, b):
        await db_session.execute(
            insert(SeaTag).values(
                sound_event_annotation_id=event_id,
                tag_id=tag.id,
                created_by_id=admin.id,
                created_on=datetime.datetime.now(datetime.timezone.utc),
            )
        )
    await db_session.commit()

    # Both show, and both count.
    detail = await auth_client.get(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event_id, "include_tags": True},
    )
    assert detail.status_code == 200, detail.text
    assert {t["value"] for t in detail.json()["tags"]} == {a.value, b.value}
    tasks = await auth_client.get(
        "/api/v1/annotation_tasks/",
        params={"annotation_project__eq": test_annotation_project.id, "sound_event_annotation_tag_count__eq": 2},
    )
    assert test_annotation_task.id in {t["id"] for t in tasks.json()["items"]}

    # Bulk replacing A with C leaves B.
    response = await auth_client.post(
        BULK,
        params={"annotation_project__eq": test_annotation_project.id},
        json={
            "annotation_task_ids": [test_annotation_task.id],
            "old_tag": {"key": "species", "value": a.value},
            "new_tag": {"key": "species", "value": c.value},
        },
    )
    assert response.status_code == 200, response.text
    assert _of_key(await _raw_tags(db_session, event_id), "species") == {b.value, c.value}

    # × removes one species and keeps the other.
    response = await auth_client.delete(
        TAGS, params={"sound_event_annotation_id": event_id, "key": "species", "value": c.value}
    )
    assert response.status_code == 200, response.text
    assert _of_key(await _raw_tags(db_session, event_id), "species") == {b.value}

    # Adding a species by hand collapses the box to that one.
    d = await _tag(db_session, "species")
    await db_session.execute(
        insert(SeaTag).values(
            sound_event_annotation_id=event_id,
            tag_id=a.id,
            created_by_id=admin.id,
            created_on=datetime.datetime.now(datetime.timezone.utc),
        )
    )
    await db_session.commit()
    response = await auth_client.post(
        TAGS, params={"sound_event_annotation_id": event_id, "key": "species", "value": d.value}
    )
    assert response.status_code == 200, response.text
    assert _of_key(await _raw_tags(db_session, event_id), "species") == {d.value}
