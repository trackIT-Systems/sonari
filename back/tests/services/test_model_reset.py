"""× on a model label leaves a rejection, and reset hands events back to the model (sonari#154)."""

import datetime
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api, models, schemas
from sonari.models import INCLUDE_VERSIONS

BOX = {"type": "BoundingBox", "coordinates": [0.5, 100.0, 1.5, 500.0]}
MOVED = {"type": "BoundingBox", "coordinates": [0.6, 120.0, 1.4, 480.0]}

Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _user(session: AsyncSession, username: str) -> models.User:
    return (await session.execute(select(models.User).where(models.User.username == username))).scalar_one()


class Case:
    """A task with model-written events; tag values are unique to the test."""

    def __init__(self, session: AsyncSession, task: schemas.AnnotationTask):
        self.session = session
        self.task = task
        self.suffix = uuid.uuid4().hex[:8]
        self.tags: dict[str, schemas.Tag] = {}

    async def setup(self) -> None:
        self.model = await _user(self.session, "yolobat")
        self.human = await _user(self.session, "admin")
        self.model_id, self.human_id = self.model.id, self.human.id
        for name, key in (
            ("A", "species"),
            ("B", "species"),
            ("D", "species"),
            ("p1", "pass"),
            ("note", "quality"),
        ):
            self.tags[name] = await api.tags.create(
                self.session,
                key=key,
                value=f"{name}-{self.suffix}",
                created_by=schemas.SimpleUser.model_validate(self.model),
            )
        await self.session.commit()

    def value(self, name: str) -> str:
        return self.tags[name].value

    async def event(self, links: list[tuple[str, str | None]], *, box_index: int | None = 0, run: int = 1) -> int:
        """Write an event as the model does per stage (or, with ``box_index=None``, an old one)."""
        event = await api.sound_event_annotations.create(
            self.session,
            annotation_task=self.task,
            geometry=schemas.SoundEventAnnotationCreate(geometry=BOX, tags=[]).geometry,
            created_by=schemas.SimpleUser.model_validate(self.model),
        )
        if box_index is not None:
            await self.session.execute(
                update(Sea)
                .where(Sea.id == event.id)
                .values(detector_user_id=self.model.id, detector_run_id=run, detector_box_index=box_index)
            )
        for name, source_class in links:
            await self.session.execute(
                insert(SeaTag).values(
                    created_on=_now(),
                    sound_event_annotation_id=event.id,
                    tag_id=self.tags[name].id,
                    created_by_id=self.model.id,
                    source_class=source_class,
                )
            )
        await self.session.commit()
        return event.id

    async def row(self, event_id: int):
        """Read the live event's owner, box and box index; end the read so the API can write."""
        row = (
            await self.session.execute(
                select(Sea.created_by_id, Sea.geometry, Sea.detector_box_index, Sea.detector_run_id).where(
                    Sea.id == event_id
                )
            )
        ).one()
        await self.session.commit()
        return row

    async def reasons(self, event_id: int) -> list[str]:
        reasons = (
            await self.session.scalars(
                select(Sea.version_reason).where(Sea.version_of_id == event_id).execution_options(**INCLUDE_VERSIONS)
            )
        ).all()
        await self.session.commit()
        return list(reasons)

    async def links(self, event_id: int) -> set[tuple[str, str, str | None]]:
        """(tag name, author, source_class) of the event's links."""
        rows = await self.session.execute(
            select(SeaTag.tag_id, models.User.username, SeaTag.source_class)
            .join(models.User, models.User.id == SeaTag.created_by_id, isouter=True)
            .where(SeaTag.sound_event_annotation_id == event_id)
        )
        names = {tag.id: name for name, tag in self.tags.items()}
        found = {(names[tag_id], username, cls) for tag_id, username, cls in rows}
        await self.session.commit()
        return found


@pytest.fixture
async def case(db_session: AsyncSession, test_annotation_task) -> Case:
    case = Case(db_session, test_annotation_task)
    await case.setup()
    return case


async def _shown(client: AsyncClient, case: Case, event_id: int, stage: str = "passes") -> set[str]:
    response = await client.get(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event_id, "stage": stage},
    )
    assert response.status_code == 200, response.text
    return {tag["value"].rsplit("-", 1)[0] for tag in response.json()["tags"]}


async def _remove(client: AsyncClient, event_id: int, value: str, key: str = "species") -> dict:
    response = await client.delete(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={"sound_event_annotation_id": event_id, "key": key, "value": value},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _add(client: AsyncClient, event_id: int, value: str, key: str = "species"):
    return await client.post(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={"sound_event_annotation_id": event_id, "key": key, "value": value},
    )


async def _reset(client: AsyncClient, event_id: int):
    return await client.post(
        "/api/v1/sound_event_annotations/detail/reset/",
        params={"sound_event_annotation_id": event_id, "stage": "passes"},
    )


@pytest.mark.asyncio
async def test_removing_a_model_label_rejects_it_and_adding_it_back_lifts_the_rejection(
    auth_client: AsyncClient, case: Case
):
    event = await case.event([("A", "detector"), ("B", "species_list")])
    assert await _shown(auth_client, case, event, "species_list") == {"B"}

    payload = await _remove(auth_client, event, case.value("B"))
    # The detector label shows again; the model's B stays, hidden by the rejection.
    assert {t["value"].rsplit("-", 1)[0] for t in payload["tags"]} == {"A"}
    assert await case.links(event) == {
        ("A", "yolobat", "detector"),
        ("B", "yolobat", "species_list"),
        ("B", "admin", "rejected"),
    }

    response = await _add(auth_client, event, case.value("B"))
    assert response.status_code == 200, response.text
    assert await case.links(event) == {("A", "yolobat", "detector"), ("B", "yolobat", "species_list")}
    assert await _shown(auth_client, case, event, "species_list") == {"B"}


@pytest.mark.asyncio
async def test_pass_ids_stay_and_human_labels_are_deleted_not_rejected(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("p1", "passes")])
    # Pass ids are ecohub's bookkeeping: people can't remove them (sonari#164).
    response = await auth_client.delete(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={"sound_event_annotation_id": event, "key": "pass", "value": case.value("p1")},
    )
    assert response.status_code == 400, response.text
    assert await case.links(event) == {("A", "yolobat", "detector"), ("p1", "yolobat", "passes")}

    response = await _add(auth_client, event, case.value("D"))
    assert response.status_code == 200, response.text
    await _remove(auth_client, event, case.value("D"))
    assert await case.links(event) == {("A", "yolobat", "detector"), ("p1", "yolobat", "passes")}

    # The same human label twice is refused, as before.
    assert (await _add(auth_client, event, case.value("D"))).status_code == 200
    assert (await _add(auth_client, event, case.value("D"))).status_code != 200


@pytest.mark.asyncio
async def test_reset_removes_human_labels_and_rejections_on_model_keys(
    auth_client: AsyncClient, case: Case, db_session: AsyncSession
):
    event = await case.event([("A", "detector"), ("B", "species_list")])
    assert (await _add(auth_client, event, case.value("D"))).status_code == 200
    assert (await _add(auth_client, event, case.value("note"), key="quality")).status_code == 200
    await _remove(auth_client, event, case.value("B"))
    assert await _shown(auth_client, case, event) == {"D", "note"}

    response = await _reset(auth_client, event)
    assert response.status_code == 200, response.text
    assert {t["value"].rsplit("-", 1)[0] for t in response.json()["tags"]} == {"B", "note"}
    # Only the quality tag, which the model doesn't write, stays human.
    assert await case.links(event) == {
        ("A", "yolobat", "detector"),
        ("B", "yolobat", "species_list"),
        ("note", "admin", None),
    }
    live = await case.row(event)
    assert live.created_by_id == case.model_id
    assert live.detector_box_index == 0

    reasons = await case.reasons(event)
    assert "reset" in reasons

    # Nothing left to reset: the event stays as it is, without a new version.
    assert (await _reset(auth_client, event)).status_code == 200
    assert len(await case.reasons(event)) == len(reasons)


@pytest.mark.asyncio
async def test_reset_puts_a_moved_box_back_with_its_index(
    auth_client: AsyncClient, case: Case, db_session: AsyncSession
):
    event = await case.event([("A", "detector")], box_index=3, run=7)
    response = await auth_client.patch(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event},
        json={"geometry": MOVED},
    )
    assert response.status_code == 200, response.text
    moved = await case.row(event)
    assert moved.detector_box_index is None
    assert moved.created_by_id == case.human_id

    response = await _reset(auth_client, event)
    assert response.status_code == 200, response.text
    assert response.json()["geometry"]["coordinates"] == BOX["coordinates"]
    live = await case.row(event)
    assert (live.detector_box_index, live.detector_run_id, live.created_by_id) == (3, 7, case.model_id)


@pytest.mark.asyncio
async def test_a_moved_box_does_not_take_back_an_index_a_new_box_holds(
    auth_client: AsyncClient, case: Case, db_session: AsyncSession
):
    event = await case.event([("A", "detector")], box_index=5, run=1)
    response = await auth_client.patch(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event},
        json={"geometry": MOVED},
    )
    assert response.status_code == 200, response.text
    # A re-import gave index 5 to a new box.
    await case.event([("A", "detector")], box_index=5, run=1)

    assert (await _reset(auth_client, event)).status_code == 200
    live = await case.row(event)
    assert live.detector_box_index is None
    assert live.geometry.coordinates == BOX["coordinates"]
    assert live.created_by_id == case.model_id


@pytest.mark.asyncio
async def test_old_events_go_back_to_their_last_model_state(
    auth_client: AsyncClient, case: Case, db_session: AsyncSession
):
    event = await case.event([("A", None)], box_index=None)
    # Before rejections, × deleted the model link.
    await db_session.execute(update(SeaTag).where(SeaTag.sound_event_annotation_id == event).values(source_class=None))
    await db_session.commit()
    assert (await _add(auth_client, event, case.value("D"))).status_code == 200
    await db_session.execute(
        SeaTag.__table__.delete().where(SeaTag.sound_event_annotation_id == event, SeaTag.tag_id == case.tags["A"].id)
    )
    await db_session.commit()
    assert await _shown(auth_client, case, event) == {"D"}

    assert (await _reset(auth_client, event)).status_code == 200
    assert await _shown(auth_client, case, event) == {"A"}
    assert await case.links(event) == {("A", "yolobat", None)}


@pytest.mark.asyncio
async def test_reset_is_refused_for_a_box_a_human_drew(auth_client: AsyncClient, case: Case):
    response = await auth_client.post(
        "/api/v1/sound_event_annotations/",
        params={"annotation_task_id": case.task.id},
        json={"geometry": BOX, "tags": []},
    )
    assert response.status_code == 200, response.text
    assert (await _reset(auth_client, response.json()["id"])).status_code == 409


@pytest.mark.asyncio
async def test_bulk_reset_covers_every_event_of_the_selected_tasks(auth_client: AsyncClient, case: Case):
    first = await case.event([("A", "detector")], box_index=0)
    second = await case.event([("A", "detector")], box_index=1)
    for event in (first, second):
        assert (await _add(auth_client, event, case.value("D"))).status_code == 200

    response = await auth_client.post(
        "/api/v1/annotation_tasks/bulk/sound_events/reset/",
        json={"annotation_task_ids": [case.task.id]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["sound_events_updated"] >= 2
    for event in (first, second):
        assert await _shown(auth_client, case, event) == {"A"}


async def _bulk_replace(client: AsyncClient, case: Case, old: str | None, new: str | None, **extra) -> dict:
    body: dict = {"annotation_task_ids": [case.task.id], **extra}
    if old is not None:
        body["old_tag"] = {"key": "species", "value": case.value(old)}
    if new is not None:
        body["new_tag"] = {"key": "species", "value": case.value(new)}
    response = await client.post(
        "/api/v1/annotation_tasks/bulk/sound_event_tags/replace/",
        params={"stage": "passes"},
        json=body,
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.asyncio
async def test_bulk_replace_rejects_the_model_label_it_replaces(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list"), ("p1", "passes")])
    assert await _shown(auth_client, case, event) == {"B", "p1"}

    result = await _bulk_replace(auth_client, case, "B", "D")
    assert result["sound_events_updated"] == 1
    assert await case.links(event) == {
        ("A", "yolobat", "detector"),
        ("B", "yolobat", "species_list"),
        ("B", "admin", "rejected"),
        ("p1", "yolobat", "passes"),
        ("D", "admin", None),
    }
    assert await _shown(auth_client, case, event) == {"D", "p1"}
    # A later reset brings the model's label back.
    assert (await _reset(auth_client, event)).status_code == 200
    assert await _shown(auth_client, case, event) == {"B", "p1"}


@pytest.mark.asyncio
async def test_bulk_replace_skips_labels_the_stage_does_not_show(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list")])
    # A shows only in the detector stage; in the passes stage B wins.
    result = await _bulk_replace(auth_client, case, "A", "D")
    assert result["sound_events_updated"] == 0
    assert await case.links(event) == {("A", "yolobat", "detector"), ("B", "yolobat", "species_list")}


@pytest.mark.asyncio
async def test_bulk_replace_all_keeps_passes_and_rejects_model_species(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("p1", "passes")])
    response = await auth_client.post(
        "/api/v1/annotation_tasks/bulk/sound_event_tags/replace/",
        params={"stage": "passes"},
        json={
            "annotation_task_ids": [case.task.id],
            "new_tag": {"key": "species", "value": case.value("D")},
            "replace_all": True,
        },
    )
    assert response.status_code == 200, response.text
    assert await case.links(event) == {
        ("A", "yolobat", "detector"),
        ("A", "admin", "rejected"),
        ("D", "admin", None),
        ("p1", "yolobat", "passes"),
    }


@pytest.mark.asyncio
async def test_bulk_adding_a_rejected_model_label_lifts_the_rejection(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list")])
    await _remove(auth_client, event, case.value("B"))
    assert await _shown(auth_client, case, event) == {"A"}

    await _bulk_replace(auth_client, case, None, "B")
    assert await case.links(event) == {("A", "yolobat", "detector"), ("B", "yolobat", "species_list")}
    assert await _shown(auth_client, case, event) == {"B"}


async def _undo(client: AsyncClient, event_id: int):
    return await client.post(
        "/api/v1/sound_event_annotations/detail/reset/undo/",
        params={"sound_event_annotation_id": event_id, "stage": "passes"},
    )


@pytest.mark.asyncio
async def test_undo_reset_restores_the_state_before_it(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list")], box_index=2, run=4)
    assert (await _add(auth_client, event, case.value("D"))).status_code == 200
    await _remove(auth_client, event, case.value("B"))
    response = await auth_client.patch(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event},
        json={"geometry": MOVED},
    )
    assert response.status_code == 200, response.text
    before = await case.links(event)

    assert (await _reset(auth_client, event)).status_code == 200
    assert await _shown(auth_client, case, event) == {"B"}

    response = await _undo(auth_client, event)
    assert response.status_code == 200, response.text
    assert {t["value"].rsplit("-", 1)[0] for t in response.json()["tags"]} == {"D"}
    assert await case.links(event) == before
    live = await case.row(event)
    assert live.geometry.coordinates == MOVED["coordinates"]
    assert (live.detector_box_index, live.created_by_id) == (None, case.human_id)
    assert (await case.reasons(event)).count("reset") == 1

    # Redo is a reset again; undo again works on that one.
    assert (await _reset(auth_client, event)).status_code == 200
    assert (await _undo(auth_client, event)).status_code == 200
    assert await case.links(event) == before


@pytest.mark.asyncio
async def test_undo_reset_is_refused_after_a_later_edit(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector")])
    assert (await _undo(auth_client, event)).status_code == 409

    assert (await _add(auth_client, event, case.value("D"))).status_code == 200
    assert (await _reset(auth_client, event)).status_code == 200
    assert (await _add(auth_client, event, case.value("note"), key="quality")).status_code == 200
    assert (await _undo(auth_client, event)).status_code == 409


# --- Reset to a point of the task's history (whole task) ---------------------------------

DRAWN = {"type": "BoundingBox", "coordinates": [2.0, 200.0, 2.5, 600.0]}


def _edit(edit_id: str) -> dict[str, str]:
    return {"X-Sonari-Edit-Id": edit_id}


async def _history(client: AsyncClient, case: Case) -> dict:
    response = await client.get("/api/v1/annotation_tasks/detail/history/", params={"annotation_task_id": case.task.id})
    assert response.status_code == 200, response.text
    return response.json()


async def _restore(client: AsyncClient, case: Case, **body):
    return await client.post(
        "/api/v1/annotation_tasks/detail/restore/", params={"annotation_task_id": case.task.id}, json=body
    )


async def _live_ids(case: Case) -> set[int]:
    ids = set(await case.session.scalars(select(Sea.id).where(Sea.annotation_task_id == case.task.id)))
    await case.session.commit()
    return ids


@pytest.mark.asyncio
async def test_restore_to_the_import_undoes_every_edit_of_the_task(auth_client: AsyncClient, case: Case):
    kept = await case.event([("A", "detector"), ("B", "species_list")], box_index=0)
    gone = await case.event([("A", "detector")], box_index=1)

    first = str(uuid.uuid4())
    response = await auth_client.post(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={"sound_event_annotation_id": kept, "key": "species", "value": case.value("D")},
        headers=_edit(first),
    )
    assert response.status_code == 200, response.text
    response = await auth_client.patch(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": kept},
        json={"geometry": MOVED},
        headers=_edit(first),
    )
    assert response.status_code == 200, response.text
    response = await auth_client.delete(
        "/api/v1/sound_event_annotations/detail/", params={"sound_event_annotation_id": gone}, headers=_edit(first)
    )
    assert response.status_code == 200, response.text
    response = await auth_client.post(
        "/api/v1/sound_event_annotations/",
        params={"annotation_task_id": case.task.id},
        json={"geometry": DRAWN, "tags": []},
        headers=_edit(first),
    )
    assert response.status_code == 200, response.text
    drawn = response.json()["id"]

    response = await _restore(auth_client, case, edit_id=None)
    assert response.status_code == 200, response.text
    counts = {key: response.json()[key] for key in ("restored", "recreated", "deleted")}
    assert counts == {"restored": 1, "recreated": 1, "deleted": 1}

    # The deleted box is back under its id, the drawn one is gone.
    assert await _live_ids(case) == {kept, gone}
    row = await case.row(kept)
    assert row.geometry.coordinates == BOX["coordinates"]
    assert (row.created_by_id, row.detector_box_index) == (case.model_id, 0)
    assert await case.links(kept) == {("A", "yolobat", "detector"), ("B", "yolobat", "species_list")}
    back = await case.row(gone)
    assert back.detector_box_index == 1
    assert await case.links(gone) == {("A", "yolobat", "detector")}
    assert "restored" in await case.reasons(kept)

    # The restore is a step of its own, and the step before it can be restored again.
    history = await _history(auth_client, case)
    sessions = {v["superseded_edit_id"] for v in history["versions"]}
    assert first in sessions and len(sessions) == 2
    response = await _restore(auth_client, case, edit_id=first)
    assert response.status_code == 200, response.text
    assert await _live_ids(case) == {kept, drawn}
    assert ("D", "admin", "human") in await case.links(kept) or ("D", "admin", None) in await case.links(kept)


@pytest.mark.asyncio
async def test_restore_to_a_middle_step_keeps_earlier_edits(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector")])
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for edit_id, name in ((first, "D"), (second, "note")):
        response = await auth_client.post(
            "/api/v1/sound_event_annotations/detail/tags/",
            params={
                "sound_event_annotation_id": event,
                "key": case.tags[name].key,
                "value": case.value(name),
            },
            headers=_edit(edit_id),
        )
        assert response.status_code == 200, response.text

    response = await _restore(auth_client, case, edit_id=first)
    assert response.status_code == 200, response.text
    names = {name for name, _, _ in await case.links(event)}
    assert names == {"A", "D"}


@pytest.mark.asyncio
async def test_restore_keeps_the_newest_model_labels(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list")])
    response = await _add(auth_client, event, case.value("D"))
    assert response.status_code == 200, response.text

    # A species-list revision after the edit: B becomes D... for the model, here A.
    await case.session.execute(
        update(SeaTag)
        .where(SeaTag.sound_event_annotation_id == event, SeaTag.source_class == "species_list")
        .values(tag_id=case.tags["A"].id)
    )
    await case.session.commit()

    response = await _restore(auth_client, case, edit_id=None)
    assert response.status_code == 200, response.text
    assert await case.links(event) == {("A", "yolobat", "detector"), ("A", "yolobat", "species_list")}


@pytest.mark.asyncio
async def test_a_model_step_sets_the_stage_the_task_shows(auth_client: AsyncClient, case: Case):
    event = await case.event([("A", "detector"), ("B", "species_list"), ("p1", "passes")])
    response = await _add(auth_client, event, case.value("D"))
    assert response.status_code == 200, response.text

    history = await _history(auth_client, case)
    assert history["stages"] == ["detector", "species_list", "passes"]
    live = next(item for item in history["live"] if item["id"] == event)
    shown = {stage: {t["value"].rsplit("-", 1)[0] for t in tags} for stage, tags in live["stage_tags"].items()}
    # The human species label wins over the model's in every stage.
    assert shown == {"detector": {"D"}, "species_list": {"D"}, "passes": {"D", "p1"}}
    # The import step shows the model labels per stage.
    import_state = next(v for v in history["versions"] if v["version_of_id"] == event)
    shown = {stage: {t["value"].rsplit("-", 1)[0] for t in tags} for stage, tags in import_state["stage_tags"].items()}
    assert shown == {"detector": {"A"}, "species_list": {"B"}, "passes": {"B", "p1"}}

    response = await _restore(auth_client, case, stage="detector")
    assert response.status_code == 200, response.text
    assert response.json()["stage"] == "detector"
    task = await auth_client.get(
        "/api/v1/annotation_tasks/detail/",
        params={
            "annotation_task_id": case.task.id,
            "include_sound_event_annotations": True,
            "include_sound_event_tags": True,
        },
    )
    assert task.json()["stage"] == "detector"
    tags = {t["value"].rsplit("-", 1)[0] for e in task.json()["sound_event_annotations"] for t in e["tags"]}
    assert tags == {"A"}

    # Back to the project's own stage: the task keeps no stage of its own.
    response = await _restore(auth_client, case, stage="passes")
    assert response.status_code == 200, response.text
    assert response.json()["stage"] == "passes"
    stage = await case.session.scalar(
        select(models.AnnotationTask.stage).where(models.AnnotationTask.id == case.task.id)
    )
    await case.session.commit()
    assert stage is None


@pytest.mark.asyncio
async def test_restore_to_an_unknown_step_is_refused(auth_client: AsyncClient, case: Case):
    await case.event([("A", "detector")])
    response = await _restore(auth_client, case, edit_id=str(uuid.uuid4()))
    assert response.status_code == 404, response.text
    response = await _restore(auth_client, case, edit_id=str(uuid.uuid4()), stage="detector")
    assert response.status_code == 422, response.text
