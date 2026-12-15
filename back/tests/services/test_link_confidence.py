"""Readers take a link's confidence, else the features of older rows (database-concept.md §8.4).

Since sonari#150 ecohub writes the confidence on each model tag link, per stage, and no
confidence features. One task holds three events:

- ``staged``: written per stage, A (detector, 0.9), B (species list, 0.6) and the call type T
  (detector, 0.5); no features.
- ``old``: written before, A without a stage and the feature ``detection_confidence:A`` (0.3).
- ``drawn``: drawn by a reviewer, the human tag H; no confidence anywhere.
"""

import datetime
import uuid

import pytest
from httpx import AsyncClient
from soundevent import data
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from sonari import api, models, schemas
from sonari.filters.annotation_tasks import AnnotationTaskFilter
from sonari.services.confidence import confidence_columns
from sonari.services.label_resolution import use_stage

BOX = {"type": "BoundingBox", "coordinates": [0.5, 100.0, 1.5, 500.0]}


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _user(session: AsyncSession, username: str) -> models.User:
    return (await session.execute(select(models.User).where(models.User.username == username))).scalar_one()


class Scene:
    def __init__(self, session: AsyncSession, task: schemas.AnnotationTask):
        self.session = session
        self.task = task
        self.suffix = uuid.uuid4().hex[:8]
        self.tags: dict[str, schemas.Tag] = {}

    async def setup(self) -> None:
        self.model = await _user(self.session, "yolobat")
        self.human = await _user(self.session, "admin")
        for name, key in (("A", "species"), ("B", "species"), ("H", "species"), ("T", "type")):
            self.tags[name] = await api.tags.create(
                self.session,
                key=key,
                value=f"{name}-{self.suffix}",
                created_by=schemas.SimpleUser.model_validate(self.model),
            )
        model, human = self.model.id, self.human.id
        self.staged = await self._event(
            self.model, [("A", model, "detector", 0.9), ("B", model, "species_list", 0.6), ("T", model, "detector", 0.5)]
        )
        self.old = await self._event(self.model, [("A", model, None, None)])
        self.session.add(
            models.SoundEventAnnotationFeature(
                sound_event_annotation_id=self.old, name=f"detection_confidence:{self.tags['A'].value}", value=0.3
            )
        )
        self.drawn = await self._event(self.human, [("H", human, None, None)])
        await self.session.commit()

    async def _event(self, creator: models.User, links) -> int:
        event = await api.sound_event_annotations.create(
            self.session,
            annotation_task=self.task,
            geometry=schemas.SoundEventAnnotationCreate(geometry=BOX, tags=[]).geometry,
            created_by=schemas.SimpleUser.model_validate(creator),
        )
        for name, user_id, source_class, confidence in links:
            await self.session.execute(
                insert(models.SoundEventAnnotationTag).values(
                    created_on=_now(),
                    sound_event_annotation_id=event.id,
                    tag_id=self.tags[name].id,
                    created_by_id=user_id,
                    source_class=source_class,
                    confidence=confidence,
                )
            )
        return event.id

    def value(self, name: str) -> str:
        return self.tags[name].value

    def name(self, value: str) -> str:
        return value.rsplit("-", 1)[0]


@pytest.fixture
async def scene(db_session: AsyncSession, test_annotation_task) -> Scene:
    scene = Scene(db_session, test_annotation_task)
    await scene.setup()
    return scene


async def _matches(scene: Scene, stage: str, **filters) -> bool:
    with use_stage(stage):
        tasks, _ = await api.annotation_tasks.get_many(
            scene.session,
            limit=10,
            filters=[models.AnnotationTask.id == scene.task.id, AnnotationTaskFilter(**filters)],
        )
    return len(tasks) == 1


@pytest.mark.asyncio
async def test_the_confidence_filter_reads_the_shown_links_and_old_features(scene: Scene):
    # Detector: A shows on the staged event with 0.9.
    assert await _matches(scene, "detector", confidence__gt=0.85)
    # Species list: B (0.6) replaces A; nothing above 0.85 shows.
    assert not await _matches(scene, "species_list", confidence__gt=0.85)
    assert await _matches(scene, "species_list", confidence__gt=0.55, confidence__lt=0.65)
    # The old event's A still reads its feature.
    assert await _matches(
        scene,
        "species_list",
        confidence__lt=0.35,
        sound_event_annotation_tag__keys="species",
        sound_event_annotation_tag__values=scene.value("A"),
    )
    # The human tag has no confidence.
    assert not await _matches(
        scene,
        "detector",
        confidence__gt=0.0,
        sound_event_annotation_tag__keys="species",
        sound_event_annotation_tag__values=scene.value("H"),
    )


@pytest.mark.asyncio
async def test_the_median_filter_and_tag_stats_use_the_same_values(scene: Scene):
    # Detector: A 0.9, T 0.5, old A 0.3 → median 0.5. Species list: B 0.6, T 0.5, A 0.3 → 0.5.
    assert await _matches(scene, "detector", median_confidence__gt=0.45, median_confidence__lt=0.55)
    # Per tag: A in the detector stage is 0.9 and 0.3 → 0.6.
    assert await _matches(
        scene,
        "detector",
        median_confidence__gt=0.55,
        median_confidence__lt=0.65,
        sound_event_annotation_tag__keys="species",
        sound_event_annotation_tag__values=scene.value("A"),
    )

    async def stats(stage: str) -> dict[str, tuple]:
        with use_stage(stage):
            task = await api.annotation_tasks.get(scene.session, scene.task.id, include_sound_event_tags=True)
        return {
            scene.name(s.value): (s.count, s.median_confidence, s.max_confidence) for s in task.sound_event_tag_stats
        }

    detector = await stats("detector")
    assert detector["A"] == (2, pytest.approx(0.6), pytest.approx(0.9))
    assert detector["T"] == (1, pytest.approx(0.5), pytest.approx(0.5))
    assert detector["H"] == (1, None, None)
    species_list = await stats("species_list")
    assert species_list["B"] == (1, pytest.approx(0.6), pytest.approx(0.6))
    assert species_list["A"] == (1, pytest.approx(0.3), pytest.approx(0.3))


@pytest.mark.asyncio
async def test_event_payloads_carry_the_confidence_of_the_shown_links(auth_client: AsyncClient, scene: Scene):
    async def confidences(stage: str) -> dict[int, dict[str, float]]:
        response = await auth_client.get(
            "/api/v1/annotation_tasks/detail/",
            params={"annotation_task_id": scene.task.id, "include_sound_event_annotations": True, "stage": stage},
        )
        assert response.status_code == 200, response.text
        return {
            event["id"]: {scene.name(c["value"]): c["confidence"] for c in event["tag_confidences"]}
            for event in response.json()["sound_event_annotations"]
        }

    detector = await confidences("detector")
    assert detector[scene.staged] == {"A": 0.9, "T": 0.5}
    assert detector[scene.old] == {}
    assert detector[scene.drawn] == {}
    assert (await confidences("species_list"))[scene.staged] == {"B": 0.6, "T": 0.5}


@pytest.mark.asyncio
async def test_history_shows_the_confidence_of_each_versioned_link(auth_client: AsyncClient, scene: Scene):
    response = await auth_client.post(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={"sound_event_annotation_id": scene.staged, "key": "species", "value": scene.value("H")},
        headers={"X-Sonari-Edit-Id": str(uuid.uuid4())},
    )
    assert response.status_code == 200, response.text
    response = await auth_client.get(
        "/api/v1/annotation_tasks/detail/history/", params={"annotation_task_id": scene.task.id}
    )
    assert response.status_code == 200, response.text
    (version,) = schemas.SoundEventTaskHistory.model_validate(response.json()).versions
    assert {scene.name(t.value): t.confidence for t in version.tags} == {"A": 0.9, "B": 0.6, "T": 0.5}


@pytest.mark.asyncio
async def test_exports_map_the_stages_onto_their_confidence_columns(scene: Scene):
    events = {
        event.id: event
        for event in await scene.session.scalars(
            select(models.SoundEventAnnotation)
            .where(models.SoundEventAnnotation.id.in_([scene.staged, scene.old, scene.drawn]))
            .options(
                selectinload(models.SoundEventAnnotation.tag_links),
                selectinload(models.SoundEventAnnotation.features),
            )
        )
    }
    assert confidence_columns(events[scene.staged]) == {"detection_confidence": 0.9, "species_confidence": 0.6}
    assert confidence_columns(events[scene.old]) == {"detection_confidence": 0.3, "species_confidence": None}
    assert confidence_columns(events[scene.drawn]) == {"detection_confidence": None, "species_confidence": None}


@pytest.mark.asyncio
async def test_prediction_stats_count_staged_events_as_predictions(
    auth_client: AsyncClient, scene: Scene, test_user
):
    scene.session.add(
        models.AnnotationStatusBadge(
            annotation_task_id=scene.task.id, state=data.AnnotationState.completed, user_id=test_user.id
        )
    )
    await scene.session.commit()

    response = await auth_client.get(
        "/api/v1/annotation_projects/detail/prediction_history/",
        params={"annotation_project_id": scene.task.annotation_project_id},
    )
    assert response.status_code == 200, response.text
    stats = schemas.PredictionHistoryStats.model_validate(response.json())

    # The staged event shows B and T in the default stage (passes falls back to the species
    # list, then the detector); its detector A doesn't count. The old event's A does.
    confirmed = {scene.name(s.value): s.confirmed for s in stats.species}
    assert confirmed == {"A": 1, "B": 1, "T": 1}
    assert stats.predicted_events == 2
    assert {scene.name(s.value) for s in stats.added} == {"H"}
