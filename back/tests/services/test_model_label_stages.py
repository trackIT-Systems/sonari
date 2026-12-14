"""Schema for model labels per stage (sonari#150, docs/database-concept.md §8.2)."""

import datetime
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api, models, schemas

BOX = {"type": "BoundingBox", "coordinates": [0.5, 100.0, 1.5, 500.0]}
Sea = models.SoundEventAnnotation
SeaTag = models.SoundEventAnnotationTag


async def _model_user(session: AsyncSession) -> models.User:
    return (await session.execute(select(models.User).where(models.User.username == "yolobat"))).scalar_one()


async def _event(session: AsyncSession, task: schemas.AnnotationTask, user: models.User, **columns) -> int:
    event = await api.sound_event_annotations.create(
        session,
        annotation_task=task,
        geometry=schemas.SoundEventAnnotationCreate(geometry=BOX, tags=[]).geometry,
        created_by=schemas.SimpleUser.model_validate(user),
    )
    if columns:
        await session.execute(update(Sea).where(Sea.id == event.id).values(**columns))
    await session.commit()
    return event.id


async def _tag(session: AsyncSession, user: models.User) -> schemas.Tag:
    tag = await api.tags.create(
        session,
        key="species",
        value=f"Species {uuid.uuid4().hex[:8]}",
        created_by=schemas.SimpleUser.model_validate(user),
    )
    await session.commit()
    return tag


async def _link(session: AsyncSession, event_id: int, tag_id: int, user_id, **columns) -> None:
    await session.execute(
        insert(SeaTag).values(
            created_on=_now(), sound_event_annotation_id=event_id, tag_id=tag_id, created_by_id=user_id, **columns
        )
    )
    await session.commit()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _rejected(session: AsyncSession, statement) -> bool:
    """Whether a unique index rejects the statement."""
    try:
        await session.execute(statement)
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        assert "unique" in str(error.orig).lower(), error
        return True
    return False


@pytest.mark.asyncio
async def test_a_model_attaches_a_tag_once_per_stage(db_session: AsyncSession, test_annotation_task):
    model = await _model_user(db_session)
    event_id = await _event(db_session, test_annotation_task, model)
    tag = await _tag(db_session, model)

    await _link(db_session, event_id, tag.id, model.id, source_class="detector", confidence=0.9)
    await _link(db_session, event_id, tag.id, model.id, source_class="species_list", confidence=0.7)

    same_stage = insert(SeaTag).values(
        created_on=_now(),
        sound_event_annotation_id=event_id,
        tag_id=tag.id,
        created_by_id=model.id,
        source_class="species_list",
    )
    assert await _rejected(db_session, same_stage)
    links = (
        await db_session.execute(
            select(SeaTag.source_class, SeaTag.confidence)
            .where(SeaTag.sound_event_annotation_id == event_id)
            .order_by(SeaTag.id)
        )
    ).all()
    assert [tuple(link) for link in links] == [("detector", 0.9), ("species_list", 0.7)]


@pytest.mark.asyncio
async def test_links_without_stage_or_author_stay_unique(db_session: AsyncSession, test_annotation_task, test_user):
    """NULL counts as one value: today's writers can't attach a tag twice."""
    event_id = await _event(db_session, test_annotation_task, test_user)
    tag = await _tag(db_session, test_user)

    await _link(db_session, event_id, tag.id, test_user.id)
    by_user = insert(SeaTag).values(
        created_on=_now(), sound_event_annotation_id=event_id, tag_id=tag.id, created_by_id=test_user.id
    )
    assert await _rejected(db_session, by_user)

    await _link(db_session, event_id, tag.id, None)
    without_author = insert(SeaTag).values(
        created_on=_now(), sound_event_annotation_id=event_id, tag_id=tag.id, created_by_id=None
    )
    assert await _rejected(db_session, without_author)


@pytest.mark.asyncio
async def test_one_live_event_per_box(db_session: AsyncSession, test_annotation_task):
    model = await _model_user(db_session)
    box = {"detector_user_id": model.id, "detector_run_id": 7, "detector_box_index": 3}
    first = await _event(db_session, test_annotation_task, model, **box)

    second = await _event(db_session, test_annotation_task, model)
    assert await _rejected(db_session, update(Sea).where(Sea.id == second).values(**box))
    model = await _model_user(db_session)  # the rollback expired it

    # Versions and events without an index stay out of the index.
    await db_session.execute(
        update(Sea)
        .where(Sea.id == second)
        .values(**box, version_of_id=first, superseded_on=models.SoundEventAnnotation.created_on)
    )
    await db_session.commit()
    await _event(db_session, test_annotation_task, model, detector_user_id=model.id, detector_run_id=7)
    await _event(db_session, test_annotation_task, model, detector_user_id=model.id, detector_run_id=7)


@pytest.mark.asyncio
async def test_one_revision_row_per_run_and_revision(db_session: AsyncSession):
    run = 100_000 + uuid.uuid4().int % 100_000

    async def add(revision_id: int | None, trigger: str) -> bool:
        return not await _rejected(
            db_session,
            insert(models.PostprocessRevision).values(
                created_on=_now(), ecohub_run_id=run, ecohub_revision_id=revision_id, trigger=trigger
            ),
        )

    assert await add(None, "analyze")
    assert not await add(None, "analyze")
    assert await add(5, "user")
    assert not await add(5, "user")


@pytest.mark.asyncio
async def test_versions_keep_box_and_link_columns(
    auth_client: AsyncClient, db_session: AsyncSession, test_annotation_task
):
    model = await _model_user(db_session)
    event_id = await _event(
        db_session,
        test_annotation_task,
        model,
        detector_user_id=model.id,
        detector_run_id=11,
        detector_box_index=0,
    )
    revision_id = (
        await db_session.execute(
            insert(models.PostprocessRevision)
            .values(created_on=_now(), ecohub_run_id=200_000 + uuid.uuid4().int % 100_000, trigger="analyze")
            .returning(models.PostprocessRevision.id)
        )
    ).scalar_one()
    tag = await _tag(db_session, model)
    await _link(
        db_session,
        event_id,
        tag.id,
        model.id,
        source_class="species_list",
        confidence=0.66,
        postprocess_revision_id=revision_id,
    )

    response = await auth_client.patch(
        "/api/v1/sound_event_annotations/detail/",
        params={"sound_event_annotation_id": event_id},
        json={"geometry": {"type": "BoundingBox", "coordinates": [0.6, 100.0, 1.5, 500.0]}},
        headers={"X-Sonari-Edit-Id": str(uuid.uuid4())},
    )
    assert response.status_code == 200, response.text

    version = (
        await db_session.execute(
            select(Sea.id, Sea.detector_user_id, Sea.detector_run_id, Sea.detector_box_index)
            .where(Sea.version_of_id == event_id)
            .execution_options(**models.INCLUDE_VERSIONS)
        )
    ).one()
    assert tuple(version)[1:] == (model.id, 11, 0)
    link = (
        await db_session.execute(
            select(SeaTag.tag_id, SeaTag.source_class, SeaTag.confidence, SeaTag.postprocess_revision_id).where(
                SeaTag.sound_event_annotation_id == version.id
            )
        )
    ).one()
    assert tuple(link) == (tag.id, "species_list", 0.66, revision_id)


@pytest.mark.asyncio
async def test_projects_default_to_the_passes_stage(auth_client: AsyncClient, db_session: AsyncSession):
    """Writers that don't know the column (ecohub at its sonari pin) get the default."""
    name = f"stage_{uuid.uuid4().hex[:8]}"
    project_id = (
        await db_session.execute(
            insert(models.AnnotationProject.__table__)
            .values(
                name=name,
                description="",
                is_guided_tour=False,
                tag_scope="auto",
                created_on=datetime.datetime.now(datetime.timezone.utc),
            )
            .returning(models.AnnotationProject.id)
        )
    ).scalar_one()
    await db_session.commit()

    response = await auth_client.get(
        "/api/v1/annotation_projects/detail/", params={"annotation_project_id": project_id}
    )
    assert response.status_code == 200, response.text
    assert response.json()["default_stage"] == "passes"
