"""Which tag links show per stage (sonari#151, docs/database-concept.md §8.6)."""

import datetime
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import api, models, schemas
from sonari.services.label_resolution import (
    Link,
    effective_links_subquery,
    resolve_links,
    use_stage,
)

BOX = {"type": "BoundingBox", "coordinates": [0.5, 100.0, 1.5, 500.0]}
STAGES = ("detector", "species_list", "passes")


# --- Python rule -----------------------------------------------------------------------


def _shown(links: list[Link], stage: str) -> list[tuple[int, str]]:
    return [(link.tag_id, link.cls) for link in resolve_links(links, stage)]


def test_old_links_count_as_detector_or_human():
    model = Link(tag_id=1, key="species", source_class=None, by_model=True)
    human = Link(tag_id=2, key="type", source_class=None, by_model=False)

    assert model.cls == "detector"
    assert human.cls == "human"
    for stage in STAGES:
        assert _shown([model, human], stage) == [(1, "detector"), (2, "human")]


def test_each_stage_shows_its_label_and_falls_back_per_key():
    links = [
        Link(1, "species", "detector", True),
        Link(2, "species", "species_list", True),
        Link(3, "species", "passes", True),
        Link(4, "pass", "passes", True),
        Link(5, "type", "detector", True),
    ]

    assert _shown(links, "detector") == [(1, "detector"), (5, "detector")]
    assert _shown(links, "species_list") == [(2, "species_list"), (5, "detector")]
    assert _shown(links, "passes") == [(3, "passes"), (4, "passes"), (5, "detector")]


def test_a_human_label_hides_the_model_labels_of_its_key():
    links = [
        Link(1, "species", "detector", True),
        Link(3, "species", "passes", True),
        Link(9, "species", "human", False),
        Link(5, "type", "detector", True),
    ]

    for stage in STAGES:
        assert _shown(links, stage) == [(9, "human"), (5, "detector")]


def test_a_rejection_hides_its_tag_and_the_next_stage_shows():
    links = [
        Link(1, "species", "detector", True),
        Link(2, "species", "species_list", True),
        Link(2, "species", "rejected", False),
    ]

    assert _shown(links, "species_list") == [(1, "detector")]
    assert _shown(links, "passes") == [(1, "detector")]
    assert _shown(links, "detector") == [(1, "detector")]


# --- SQL and endpoints ---------------------------------------------------------------


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _user(session: AsyncSession, username: str) -> models.User:
    return (await session.execute(select(models.User).where(models.User.username == username))).scalar_one()


class Scene:
    """One task with an event per case; tag values are unique to the test."""

    def __init__(self, session: AsyncSession, task: schemas.AnnotationTask):
        self.session = session
        self.task = task
        self.suffix = uuid.uuid4().hex[:8]
        self.tags: dict[str, schemas.Tag] = {}

    async def setup(self) -> None:
        self.model = await _user(self.session, "yolobat")
        self.human = await _user(self.session, "admin")
        for name, key in (
            ("A", "species"),
            ("B", "species"),
            ("C", "species"),
            ("D", "species"),
            ("p1", "pass"),
            ("assigned", "pass_state"),
            ("unassigned", "pass_state"),
        ):
            self.tags[name] = await api.tags.create(
                self.session,
                key=key,
                value=f"{name}-{self.suffix}",
                created_by=schemas.SimpleUser.model_validate(self.model),
            )

        model, human = self.model.id, self.human.id
        self.old = await self._event([("A", model, None)])
        self.three = await self._event(
            [
                ("A", model, "detector"),
                ("B", model, "species_list"),
                ("C", model, "passes"),
                ("p1", model, "passes"),
                ("assigned", model, "passes"),
            ]
        )
        self.no_pass = await self._event(
            [("A", model, "detector"), ("B", model, "species_list"), ("unassigned", model, "passes")]
        )
        self.human_label = await self._event(
            [("A", model, "detector"), ("C", model, "passes"), ("D", human, None)]
        )
        self.rejected = await self._event(
            [("A", model, "detector"), ("B", model, "species_list"), ("B", human, "rejected")]
        )
        await self.session.commit()

    async def _event(self, links: list[tuple[str, object, str | None]]) -> int:
        event = await api.sound_event_annotations.create(
            self.session,
            annotation_task=self.task,
            geometry=schemas.SoundEventAnnotationCreate(geometry=BOX, tags=[]).geometry,
            created_by=schemas.SimpleUser.model_validate(self.model),
        )
        for name, user_id, source_class in links:
            await self.session.execute(
                insert(models.SoundEventAnnotationTag).values(
                    created_on=_now(),
                    sound_event_annotation_id=event.id,
                    tag_id=self.tags[name].id,
                    created_by_id=user_id,
                    source_class=source_class,
                )
            )
        return event.id

    def names(self, values: list[str]) -> set[str]:
        return {value.rsplit("-", 1)[0] for value in values}

    @property
    def events(self) -> list[int]:
        return [self.old, self.three, self.no_pass, self.human_label, self.rejected]


#: Per stage and event: the tags that show (names without the test suffix).
EXPECTED = {
    "detector": {
        "old": {"A"},
        "three": {"A"},
        "no_pass": {"A"},
        "human_label": {"D"},
        "rejected": {"A"},
    },
    "species_list": {
        "old": {"A"},
        "three": {"B"},
        "no_pass": {"B"},
        "human_label": {"D"},
        "rejected": {"A"},
    },
    "passes": {
        "old": {"A"},
        "three": {"C", "p1", "assigned"},
        "no_pass": {"B", "unassigned"},
        "human_label": {"D"},
        "rejected": {"A"},
    },
}


@pytest.fixture
async def scene(db_session: AsyncSession, test_annotation_task) -> Scene:
    scene = Scene(db_session, test_annotation_task)
    await scene.setup()
    return scene


def _by_name(scene: Scene) -> dict[str, int]:
    return {
        "old": scene.old,
        "three": scene.three,
        "no_pass": scene.no_pass,
        "human_label": scene.human_label,
        "rejected": scene.rejected,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES)
async def test_sql_shows_the_labels_of_the_stage(db_session: AsyncSession, scene: Scene, stage: str):
    sub = effective_links_subquery(stage)
    rows = (
        await db_session.execute(
            select(sub.c.sound_event_annotation_id, models.Tag.value)
            .join(models.Tag, models.Tag.id == sub.c.tag_id)
            .where(sub.c.sound_event_annotation_id.in_(scene.events))
        )
    ).all()
    shown: dict[int, list[str]] = {}
    for event_id, value in rows:
        shown.setdefault(event_id, []).append(value)

    for name, event_id in _by_name(scene).items():
        assert scene.names(shown.get(event_id, [])) == EXPECTED[stage][name], name


@pytest.mark.asyncio
async def test_sql_without_a_stage_uses_the_project_default(db_session: AsyncSession, scene: Scene):
    async def shown() -> set[str]:
        sub = effective_links_subquery()
        values = await db_session.scalars(
            select(models.Tag.value)
            .join(sub, sub.c.tag_id == models.Tag.id)
            .where(sub.c.sound_event_annotation_id == scene.three)
        )
        return scene.names(list(values))

    assert await shown() == EXPECTED["passes"]["three"]

    project = await db_session.get(models.AnnotationProject, scene.task.annotation_project_id)
    project.default_stage = "detector"
    await db_session.commit()
    assert await shown() == EXPECTED["detector"]["three"]

    with use_stage("species_list"):
        assert await shown() == EXPECTED["species_list"]["three"]


async def _task_events(client: AsyncClient, task_id: int, stage: str | None) -> dict[int, dict]:
    params: dict = {"annotation_task_id": task_id, "include_sound_event_annotations": True}
    if stage is not None:
        params["stage"] = stage
    response = await client.get("/api/v1/annotation_tasks/detail/", params=params)
    assert response.status_code == 200, response.text
    return {event["id"]: event for event in response.json()["sound_event_annotations"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", STAGES)
async def test_task_detail_returns_the_tags_of_the_stage(auth_client: AsyncClient, scene: Scene, stage: str):
    events = await _task_events(auth_client, scene.task.id, stage)

    for name, event_id in _by_name(scene).items():
        assert scene.names([tag["value"] for tag in events[event_id]["tags"]]) == EXPECTED[stage][name], name
    no_pass = {event_id for event_id, event in events.items() if event["no_pass"]}
    assert no_pass == ({scene.no_pass} if stage == "passes" else set())


@pytest.mark.asyncio
async def test_project_default_stage_can_be_read_and_changed(auth_client: AsyncClient, scene: Scene):
    project_id = scene.task.annotation_project_id
    url = "/api/v1/annotation_projects/detail/"

    response = await auth_client.get(url, params={"annotation_project_id": project_id})
    assert response.json()["default_stage"] == "passes"
    events = await _task_events(auth_client, scene.task.id, None)
    assert scene.names([t["value"] for t in events[scene.three]["tags"]]) == EXPECTED["passes"]["three"]

    response = await auth_client.patch(
        url, params={"annotation_project_id": project_id}, json={"default_stage": "species_list"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["default_stage"] == "species_list"
    events = await _task_events(auth_client, scene.task.id, None)
    assert scene.names([t["value"] for t in events[scene.three]["tags"]]) == EXPECTED["species_list"]["three"]

    for bad in (None, "stage_four"):
        response = await auth_client.patch(url, params={"annotation_project_id": project_id}, json={"default_stage": bad})
        assert response.status_code == 422


@pytest.mark.asyncio
async def test_tag_filters_and_counts_follow_the_stage(auth_client: AsyncClient, scene: Scene):
    project_id = scene.task.annotation_project_id
    c_value = scene.tags["C"].value

    async def tasks_with_c(stage: str) -> list[int]:
        response = await auth_client.get(
            "/api/v1/annotation_tasks/",
            params={
                "annotation_project__eq": project_id,
                "sound_event_annotation_tag__keys": "species",
                "sound_event_annotation_tag__values": c_value,
                "stage": stage,
                "limit": -1,
            },
        )
        assert response.status_code == 200, response.text
        return [task["id"] for task in response.json()["items"]]

    assert await tasks_with_c("passes") == [scene.task.id]
    assert await tasks_with_c("detector") == []

    async def species_counts(stage: str) -> dict[str, int]:
        response = await auth_client.get(
            "/api/v1/annotation_projects/detail/species_counts/",
            params={"annotation_project_id": project_id, "stage": stage},
        )
        assert response.status_code == 200, response.text
        return {row["value"].rsplit("-", 1)[0]: row["count"] for row in response.json() if row["key"] == "species"}

    # detector: A on old, three, no_pass and rejected; D (human) on human_label.
    assert await species_counts("detector") == {"A": 4, "D": 1}
    assert await species_counts("species_list") == {"A": 2, "B": 2, "D": 1}
    assert await species_counts("passes") == {"A": 2, "B": 1, "C": 1, "D": 1}


@pytest.mark.asyncio
async def test_sound_event_detail_follows_the_stage(auth_client: AsyncClient, scene: Scene):
    async def tags(stage: str) -> set[str]:
        response = await auth_client.get(
            "/api/v1/sound_event_annotations/detail/",
            params={"sound_event_annotation_id": scene.human_label, "include_tags": True, "stage": stage},
        )
        assert response.status_code == 200, response.text
        return scene.names([tag["value"] for tag in response.json()["tags"]])

    for stage in STAGES:
        assert await tags(stage) == {"D"}


@pytest.mark.asyncio
async def test_adding_a_human_label_returns_the_resolved_tags(auth_client: AsyncClient, scene: Scene):
    response = await auth_client.post(
        "/api/v1/sound_event_annotations/detail/tags/",
        params={
            "sound_event_annotation_id": scene.three,
            "key": "species",
            "value": scene.tags["D"].value,
            "stage": "passes",
        },
    )
    assert response.status_code == 200, response.text
    assert scene.names([tag["value"] for tag in response.json()["tags"]]) == {"D", "p1", "assigned"}


@pytest.mark.asyncio
async def test_tag_filters_run_without_jit_and_other_queries_keep_it(db_session: AsyncSession, scene: Scene):
    """PostgreSQL only: JIT off for the statement with the per-link resolution, then back."""
    from sqlalchemy import event as sa_event, text

    from sonari.filters.annotation_tasks import AnnotationTaskFilter

    if db_session.bind.dialect.name != "postgresql":
        pytest.skip("JIT is PostgreSQL's")

    statements: list[str] = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    engine = db_session.bind.sync_engine
    sa_event.listen(engine, "before_cursor_execute", record)
    try:
        query = AnnotationTaskFilter(
            sound_event_annotation_tag__keys="species",
            sound_event_annotation_tag__values=scene.tags["C"].value,
        ).filter(select(models.AnnotationTask.id))
        with use_stage("passes"):
            assert list(await db_session.scalars(query)) == [scene.task.id]
        assert (await db_session.execute(text("SHOW jit"))).scalar() == "on"
        await db_session.scalars(select(models.Tag.id).limit(1))
    finally:
        sa_event.remove(engine, "before_cursor_execute", record)

    jit = [i for i, s in enumerate(statements) if "jit" in s.lower() and s.startswith("SET")]
    assert [statements[i] for i in jit] == ["SET LOCAL jit = off", "SET LOCAL jit TO DEFAULT"]
    assert "effective_link" in statements[jit[0] + 1]
    assert len(statements) == jit[1] + 3  # SHOW jit and the tag query run after the reset


# --- Markers and the stage switch (sonari#152) -----------------------------------------


@pytest.mark.asyncio
async def test_payloads_mark_where_a_label_differs_or_a_human_overrides(auth_client: AsyncClient, scene: Scene):
    async def sources(stage: str) -> dict[int, dict[str, tuple[str, bool, bool]]]:
        events = await _task_events(auth_client, scene.task.id, stage)
        return {
            event_id: {
                scene.names([s["value"]]).pop(): (s["source_class"], s["differs_from_detector"], s["overrides_model"])
                for s in event["tag_sources"]
            }
            for event_id, event in events.items()
        }

    detector = await sources("detector")
    assert detector[scene.three] == {"A": ("detector", False, False)}
    assert detector[scene.old] == {"A": ("detector", False, False)}
    # D replaces the model's species labels in every stage.
    assert detector[scene.human_label] == {"D": ("human", False, True)}

    species_list = await sources("species_list")
    assert species_list[scene.three] == {"B": ("species_list", True, False)}
    # B is rejected, so the detector label shows again, unmarked.
    assert species_list[scene.rejected] == {"A": ("detector", False, False)}

    passes = await sources("passes")
    assert passes[scene.three]["C"] == ("passes", True, False)
    assert passes[scene.three]["p1"] == ("passes", False, False)
    assert passes[scene.human_label] == {"D": ("human", False, True)}


@pytest.mark.asyncio
async def test_payloads_name_the_revision_of_a_model_label(auth_client: AsyncClient, scene: Scene):
    # Pass ids only hold within one revision, so the frontend groups passes by it (§8.5).
    revision = models.PostprocessRevision(
        ecohub_run_id=int(uuid.uuid4().int % 10**9), ecohub_revision_id=None, trigger="analyze"
    )
    scene.session.add(revision)
    await scene.session.flush()
    await scene.session.execute(
        update(models.SoundEventAnnotationTag)
        .where(
            models.SoundEventAnnotationTag.sound_event_annotation_id == scene.three,
            models.SoundEventAnnotationTag.tag_id == scene.tags["p1"].id,
        )
        .values(postprocess_revision_id=revision.id)
    )
    await scene.session.commit()

    events = await _task_events(auth_client, scene.task.id, "passes")
    revisions = {scene.names([s["value"]]).pop(): s["revision_id"] for s in events[scene.three]["tag_sources"]}
    assert revisions["p1"] == revision.id
    assert revisions["C"] is None


@pytest.mark.asyncio
async def test_the_project_has_stages_once_an_event_carries_staged_labels(auth_client: AsyncClient, scene: Scene):
    from sonari.cache import invalidate_cache

    project_id = scene.task.annotation_project_id
    key = f"project_has_stages:{project_id}"

    async def has_stages() -> bool:
        response = await auth_client.get(
            "/api/v1/annotation_projects/detail/", params={"annotation_project_id": project_id}
        )
        assert response.status_code == 200, response.text
        return response.json()["has_stages"]

    # Staged links alone don't count: only events written per stage carry a box index.
    invalidate_cache(key)
    assert not await has_stages()

    event = await scene.session.get(models.SoundEventAnnotation, scene.three)
    event.detector_box_index = 0
    await scene.session.commit()
    invalidate_cache(key)
    assert await has_stages()
    invalidate_cache(key)


@pytest.mark.asyncio
async def test_a_task_shows_its_own_stage(auth_client: AsyncClient, db_session: AsyncSession, scene: Scene):
    """A task reset to a model step of its history shows that stage, not the project's."""
    task = await db_session.get(models.AnnotationTask, scene.task.id)
    task.stage = "detector"
    await db_session.commit()

    events = await _task_events(auth_client, scene.task.id, None)
    for name, event_id in _by_name(scene).items():
        assert scene.names([tag["value"] for tag in events[event_id]["tags"]]) == EXPECTED["detector"][name], name

    sub = effective_links_subquery()
    values = await db_session.scalars(
        select(models.Tag.value).join(sub, sub.c.tag_id == models.Tag.id).where(sub.c.sound_event_annotation_id == scene.three)
    )
    assert scene.names(list(values)) == EXPECTED["detector"]["three"]

    async def task_ids(value: str) -> list[int]:
        response = await auth_client.get(
            "/api/v1/annotation_tasks/",
            params={
                "annotation_project__eq": scene.task.annotation_project_id,
                "sound_event_annotation_tag__keys": "species",
                "sound_event_annotation_tag__values": value,
                "limit": -1,
            },
        )
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    # The task list reads each task's stage: C only shows in the passes stage.
    assert await task_ids(scene.tags["C"].value) == []
    assert await task_ids(scene.tags["A"].value) == [scene.task.id]

    # An explicit stage still wins.
    events = await _task_events(auth_client, scene.task.id, "passes")
    assert scene.names([tag["value"] for tag in events[scene.three]["tags"]]) == EXPECTED["passes"]["three"]
