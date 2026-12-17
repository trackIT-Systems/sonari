"""Which tag links of a sound event show: one rule for every read (sonari#151).

A model writes its labels per stage (``source_class``: ``detector``, ``species_list``,
``passes``); users add ``human`` links and reject model labels with ``rejected`` links
(docs/database-concept.md §8.6). For a stage, the links that show on an event are:

1. A ``human`` link always shows. It hides every model link of its key, in every stage.
2. A ``rejected`` link never shows. It hides the model links of its tag, in every stage.
3. A model link shows when its stage is in the chosen stage's chain and no link of the
   same key shows from an earlier stage of the chain. The chains fall back per key:
   ``passes`` → ``species_list`` → ``detector``; ``species_list`` → ``detector``;
   ``detector`` alone.

A link with NULL ``source_class`` (written before stages existed) counts as ``detector``
when a model user wrote it and as ``human`` otherwise (§8.3). So in a project with
detector labels only, every link shows, except a model label whose key also has a human
label.

The stage comes from the request (:func:`use_stage`), else from the event's project
(``annotation_project.default_stage``).

:func:`effective_links` gives the rule as SQL, a drop-in for
``models.SoundEventAnnotationTag`` in a select; :func:`resolve_links` gives it in Python.
Both must agree; the tests check them on the same links.
"""

from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import and_, case, false, func, literal, or_, select
from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, aliased
from sqlalchemy.sql import ColumnElement, visitors
from sqlalchemy.sql.selectable import Subquery

from sonari import models, schemas
from sonari.schemas.annotation_projects import Stage

__all__ = [
    "MODEL_USERNAMES",
    "STAGE_CHAINS",
    "Link",
    "Stage",
    "current_stage",
    "default_stage",
    "effective_links",
    "effective_links_subquery",
    "is_no_pass",
    "ShownTags",
    "load_effective_tags",
    "resolve_event_tags",
    "resolve_task_tags",
    "scoped_effective_links",
    "resolve_links",
    "use_stage",
]

#: Users that write model labels. Their links with NULL ``source_class`` are detector labels.
MODEL_USERNAMES = frozenset({"yolobat", "birdedge", "anuravox"})

#: Model stages a stage shows, best first: per key, the first stage with a link wins.
STAGE_CHAINS: dict[str, tuple[str, ...]] = {
    "passes": ("passes", "species_list", "detector"),
    "species_list": ("species_list", "detector"),
    "detector": ("detector",),
}

HUMAN = "human"
REJECTED = "rejected"
SPECIES_KEY = "species"

_stage: ContextVar[Optional[str]] = ContextVar("sonari_label_stage", default=None)

#: Name of the subquery :func:`effective_links_subquery` builds; statements that contain
#: it run without JIT (see :func:`_without_jit`).
PER_LINK_SUBQUERY = "effective_link"


def current_stage() -> Optional[str]:
    """Stage the request asked for; None means each project's default stage."""
    return _stage.get()


@contextmanager
def use_stage(stage: Optional[str]) -> Iterator[None]:
    """Resolve labels in ``stage`` within the block (None: the project default)."""
    if stage is not None and stage not in STAGE_CHAINS:
        raise ValueError(f"Unknown stage {stage!r}")
    token = _stage.set(stage)
    try:
        yield
    finally:
        _stage.reset(token)


# --- Python --------------------------------------------------------------------------


@dataclass(frozen=True)
class Link:
    """A tag link as the resolver needs it."""

    tag_id: int
    key: str
    source_class: Optional[str]
    by_model: bool
    """The link's author is a model user (see :data:`MODEL_USERNAMES`)."""

    @property
    def cls(self) -> str:
        """``source_class`` with NULL read as ``detector`` or ``human``."""
        if self.source_class is not None:
            return self.source_class
        return "detector" if self.by_model else HUMAN


def resolve_links(links: Sequence[Link], stage: str) -> list[Link]:
    """Return the links of one event that show in ``stage``, in their input order."""
    chain = STAGE_CHAINS[stage]
    rejected_tags = {link.tag_id for link in links if link.cls == REJECTED}
    human_keys = {link.key for link in links if link.cls == HUMAN}

    best_rank: dict[str, int] = {}
    for link in links:
        if link.cls in chain and link.tag_id not in rejected_tags:
            rank = chain.index(link.cls)
            best_rank[link.key] = min(rank, best_rank.get(link.key, rank))

    shown = []
    for link in links:
        if link.cls == HUMAN:
            shown.append(link)
        elif (
            link.cls in chain
            and link.key not in human_keys
            and link.tag_id not in rejected_tags
            and chain.index(link.cls) == best_rank[link.key]
        ):
            shown.append(link)
    return shown


def is_no_pass(shown: Iterable[Link], stage: str) -> bool:
    """Stage ``passes``, and the event's model species label comes from the species list."""
    return stage == "passes" and any(link.key == SPECIES_KEY and link.cls == "species_list" for link in shown)


# --- SQL -----------------------------------------------------------------------------


def _model_user_ids():
    return select(models.User.id).where(models.User.username.in_(MODEL_USERNAMES))


def _by_model(link) -> ColumnElement[bool]:
    return func.coalesce(link.created_by_id.in_(_model_user_ids()), false())


def _cls(link) -> ColumnElement[str]:
    """``source_class`` with NULL read as ``detector`` or ``human`` (see :class:`Link`)."""
    return case(
        (link.source_class.is_not(None), link.source_class),
        (_by_model(link), literal("detector")),
        else_=literal(HUMAN),
    )


#: Model stages in fallback order. Every chain in :data:`STAGE_CHAINS` is a tail of it, so
#: comparing positions here compares ranks within any chain.
_ORDER = STAGE_CHAINS["passes"]


def _order(link) -> ColumnElement[int]:
    """Position of the link's stage in :data:`_ORDER` (NULL for human and rejected links)."""
    detector = _ORDER.index("detector")
    return case(
        *[(link.source_class == s, i) for i, s in enumerate(_ORDER)],
        (and_(link.source_class.is_(None), _by_model(link)), detector),
        else_=None,
    )


def _is_human(link) -> ColumnElement[bool]:
    return or_(link.source_class == HUMAN, and_(link.source_class.is_(None), ~_by_model(link)))


def _task_stage(task, project) -> ColumnElement[str]:
    """The stage a task shows: its own after a reset to a history step, else the project's."""
    return func.coalesce(task.stage, project.default_stage)


def _stage_order(stage) -> ColumnElement[int]:
    return case(*[(stage == s, i) for i, s in enumerate(_ORDER)], else_=None)


def _first_row(query) -> ColumnElement:
    """First row of ``query``, NULL without one.

    Not ``EXISTS``: PostgreSQL turns an ``EXISTS`` into a semi or anti join, which it may
    plan over every link in the database (see ``filters.annotation_tasks._per_task_exists``).
    A scalar subquery with ``LIMIT 1`` runs per link through the index on the event id.
    """
    return query.limit(1).scalar_subquery()


def _rejected(link) -> ColumnElement[bool]:
    """Return whether the event carries a rejection of this link's tag."""
    rejection = aliased(models.SoundEventAnnotationTag)
    return _first_row(
        select(literal(1)).where(
            rejection.sound_event_annotation_id == link.sound_event_annotation_id,
            rejection.tag_id == link.tag_id,
            rejection.source_class == REJECTED,
        )
    ).is_not(None)


def effective_links(stage: Optional[str] = None):
    """``sound_event_annotation_tag`` reduced to the links that show, on live events.

    Use it where a select joins ``models.SoundEventAnnotationTag``::

        links = effective_links()
        select(models.Tag.key).join(
            links, links.tag_id == models.Tag.id
        )

    ``source_class`` of the result is never NULL (see :func:`Link.cls`). ``stage``
    defaults to :func:`current_stage`, then to each event's project default; the column
    ``stage`` of :func:`effective_links_subquery` tells which one applied.
    """
    return aliased(models.SoundEventAnnotationTag, effective_links_subquery(stage), name="effective_link")


def effective_links_subquery(stage: Optional[str] = None):
    """Return the subquery behind :func:`effective_links`, with an extra ``stage`` column.

    With a stage (given or from :func:`use_stage`) the subquery reads the link table
    alone: callers join the live events they need. Without one, it joins each link's
    event, task and project for the project's default stage, which costs more.
    """
    stage = stage if stage is not None else current_stage()
    link = aliased(models.SoundEventAnnotationTag, name="resolved_link")
    tag = aliased(models.Tag, name="resolved_tag")

    query = select(link).join(tag, tag.id == link.tag_id)
    if stage is None:
        event = aliased(models.SoundEventAnnotation, name="resolved_event")
        task = aliased(models.AnnotationTask, name="resolved_task")
        project = aliased(models.AnnotationProject, name="resolved_project")
        query = (
            query.join(event, event.id == link.sound_event_annotation_id)
            .join(task, task.id == event.annotation_task_id)
            .join(project, project.id == task.annotation_project_id)
        )
        stage_expr = _task_stage(task, project)
        stage_order = _stage_order(stage_expr)
    else:
        stage_expr = literal(stage)
        stage_order = literal(_ORDER.index(stage))

    order = _order(link)
    other = aliased(models.SoundEventAnnotationTag, name="other_link")
    other_tag = aliased(models.Tag, name="other_tag")
    other_order = _order(other)
    # A link of the same key that shows instead: a human one, or a model one from an
    # earlier stage of the chain that isn't rejected.
    shadowed = _first_row(
        select(literal(1))
        .select_from(other)
        .join(other_tag, other_tag.id == other.tag_id)
        .where(
            other.sound_event_annotation_id == link.sound_event_annotation_id,
            other.id != link.id,
            other_tag.key == tag.key,
            or_(
                _is_human(other),
                and_(other_order >= stage_order, other_order < order, ~_rejected(other)),
            ),
        )
    ).is_not(None)

    return (
        query.with_only_columns(
            link.id,
            link.sound_event_annotation_id,
            link.tag_id,
            link.created_by_id,
            _cls(link).label("source_class"),
            link.confidence,
            link.postprocess_revision_id,
            stage_expr.label("stage"),
        )
        .where(
            or_(
                _is_human(link),
                and_(order >= stage_order, ~_rejected(link), ~shadowed),
            )
        )
        .subquery(PER_LINK_SUBQUERY)
    )


def scoped_effective_links(
    scope: Callable[[Any], ColumnElement[bool]],
    stage: Optional[str] = None,
    *,
    tag_scope: Optional[Callable[[Any], ColumnElement[bool]]] = None,
):
    """:func:`effective_links` for the live events ``scope(event)`` selects, in one pass.

    For reads that take every link of many events (counts, statistics, payloads): window
    functions over the scope's links instead of two lookups per link. Same rule and
    result as :func:`effective_links`; the scope must be part of the query, because a
    window can't be narrowed from outside. ``tag_scope(tag)`` may narrow the tags: the
    rule works per key, so leaving out whole keys doesn't change the others.

    Returns the aliased entity and the subquery, which also has ``tag_key`` and
    ``tag_value``: reading them saves a join to ``tag`` that PostgreSQL plans badly,
    because it can't estimate how many rows the windows leave.
    """
    stage = stage if stage is not None else current_stage()
    link = aliased(models.SoundEventAnnotationTag, name="scoped_link")
    tag = aliased(models.Tag, name="scoped_tag")
    event = aliased(models.SoundEventAnnotation, name="scoped_event")

    query = (
        select(link)
        .join(tag, tag.id == link.tag_id)
        .join(event, event.id == link.sound_event_annotation_id)
        .where(scope(event), event.superseded_on.is_(None))
    )
    if tag_scope is not None:
        query = query.where(tag_scope(tag))
    if stage is None:
        task = aliased(models.AnnotationTask, name="scoped_task")
        project = aliased(models.AnnotationProject, name="scoped_project")
        query = query.join(task, task.id == event.annotation_task_id).join(
            project, project.id == task.annotation_project_id
        )
        stage_expr = _task_stage(task, project)
        stage_order = _stage_order(stage_expr)
    else:
        stage_expr = literal(stage)
        stage_order = literal(_ORDER.index(stage))

    def flag(condition) -> ColumnElement[int]:
        return case((condition, 1), else_=0)

    # Rejections are few: an outer join finds them without another window and sort.
    rejection = aliased(models.SoundEventAnnotationTag, name="scoped_rejection")
    query = query.outerjoin(
        rejection,
        and_(
            rejection.sound_event_annotation_id == link.sound_event_annotation_id,
            rejection.tag_id == link.tag_id,
            rejection.source_class == REJECTED,
        ),
    )
    by_key = (link.sound_event_annotation_id, tag.key)
    order = _order(link)
    candidate = and_(order >= stage_order, rejection.id.is_(None))
    # For the markers of sonari#152: the key's detector label, and whether a model label of
    # the key exists in any stage (not rejected), which a human label then overrides.
    model_label = and_(order.is_not(None), rejection.id.is_(None))
    detector_label = and_(_cls(link) == "detector", rejection.id.is_(None))
    ranked = query.with_only_columns(
        link.id,
        link.sound_event_annotation_id,
        link.tag_id,
        link.created_by_id,
        _cls(link).label("source_class"),
        link.confidence,
        link.postprocess_revision_id,
        stage_expr.label("stage"),
        tag.key.label("tag_key"),
        tag.value.label("tag_value"),
        flag(_is_human(link)).label("human"),
        flag(candidate).label("candidate"),
        order.label("stage_rank"),
        func.max(flag(_is_human(link))).over(partition_by=by_key).label("key_human"),
        func.min(case((candidate, order), else_=None)).over(partition_by=by_key).label("best_rank"),
        func.min(case((detector_label, link.tag_id), else_=None)).over(partition_by=by_key).label("detector_tag_id"),
        func.max(flag(model_label)).over(partition_by=by_key).label("key_model"),
    ).subquery("ranked_links")

    shown = (
        select(
            ranked.c.id,
            ranked.c.sound_event_annotation_id,
            ranked.c.tag_id,
            ranked.c.created_by_id,
            ranked.c.source_class,
            ranked.c.confidence,
            ranked.c.postprocess_revision_id,
            ranked.c.stage,
            ranked.c.tag_key,
            ranked.c.tag_value,
            ranked.c.detector_tag_id,
            ranked.c.key_model,
        )
        .where(
            or_(
                ranked.c.human == 1,
                and_(
                    ranked.c.candidate == 1,
                    ranked.c.key_human == 0,
                    ranked.c.stage_rank == ranked.c.best_rank,
                ),
            )
        )
        .subquery("scoped_effective_link")
    )
    return aliased(models.SoundEventAnnotationTag, shown, name="scoped_effective_link"), shown


async def project_has_stages(session: AsyncSession, annotation_project_id: int) -> bool:
    """Whether the project holds model labels of the species-list or passes stage.

    Only events written per stage carry a box index (sonari#150), so the lookup goes
    through the partial box index per task and stops at the first such label: a project
    without stages costs one index probe per task. Cached for a few minutes.
    """
    from sonari.cache import get_or_set

    async def lookup() -> bool:
        event = aliased(models.SoundEventAnnotation, name="staged_event")
        link = aliased(models.SoundEventAnnotationTag, name="staged_link")
        found = await session.scalar(
            select(literal(1))
            .select_from(models.AnnotationTask)
            .join(event, event.annotation_task_id == models.AnnotationTask.id)
            .join(link, link.sound_event_annotation_id == event.id)
            .where(
                models.AnnotationTask.annotation_project_id == annotation_project_id,
                event.superseded_on.is_(None),
                event.detector_box_index.is_not(None),
                link.source_class.in_(("species_list", "passes")),
            )
            .limit(1)
        )
        return found is not None

    return await get_or_set(f"project_has_stages:{annotation_project_id}", lookup)


async def default_stage(
    session: AsyncSession,
    stage: Optional[str],
    *,
    project_id: Optional[int] = None,
    task_id: Optional[int] = None,
    event_id: Optional[int] = None,
) -> Optional[str]:
    """``stage``, else the stage of the task (or event's task), else the project's default.

    None when nothing names a project, or for a project whose tasks show different stages:
    the SQL then reads each event's task and project.
    """
    if stage is not None:
        return stage
    if project_id is not None:
        own = select(models.AnnotationTask.id).where(
            models.AnnotationTask.annotation_project_id == project_id, models.AnnotationTask.stage.is_not(None)
        )
        if (await session.execute(own.limit(1))).first() is not None:
            return None
        query = select(models.AnnotationProject.default_stage).where(models.AnnotationProject.id == project_id)
    elif task_id is not None or event_id is not None:
        query = (
            select(func.coalesce(models.AnnotationTask.stage, models.AnnotationProject.default_stage))
            .select_from(models.AnnotationProject)
            .join(models.AnnotationTask, models.AnnotationTask.annotation_project_id == models.AnnotationProject.id)
        )
        if task_id is not None:
            query = query.where(models.AnnotationTask.id == task_id)
        else:
            query = query.join(
                models.SoundEventAnnotation, models.SoundEventAnnotation.annotation_task_id == models.AnnotationTask.id
            ).where(models.SoundEventAnnotation.id == event_id)
    else:
        return None
    return (await session.execute(query)).scalar_one_or_none()


@dataclass
class ShownTags:
    """The tags that show on one event."""

    tags: list[schemas.Tag] = field(default_factory=list)
    no_pass: bool = False
    """Stage ``passes``, and the species label comes from the species list."""
    confidences: dict[int, float] = field(default_factory=dict)
    """Per tag id: the confidence of the shown link, where it carries one."""
    sources: list[schemas.TagSource] = field(default_factory=list)
    """Stage and markers per shown tag, in the order of ``tags``."""

    def update(self) -> dict:
        """Fields of a ``schemas.SoundEventAnnotation`` copy that shows these tags."""
        return {
            "tags": self.tags,
            "tag_sources": self.sources,
            "no_pass": self.no_pass,
            "tag_confidences": [
                schemas.TagConfidence(key=tag.key, value=tag.value, confidence=self.confidences[tag.id])
                for tag in self.tags
                if tag.id in self.confidences
            ],
        }


async def load_effective_tags(
    session: AsyncSession,
    event_ids: Sequence[int] = (),
    stage: Optional[str] = None,
    *,
    task_ids: Sequence[int] = (),
) -> dict[int, ShownTags]:
    """Per event: the tags that show, whether it is marked "no pass", and their confidence.

    Reads the events given, or every live event of the tasks given (one query per 500
    tasks instead of per 500 events). Events without a shown tag are missing.
    """
    if task_ids:
        ids, column = list(dict.fromkeys(task_ids)), "annotation_task_id"
    else:
        ids, column = list(dict.fromkeys(event_ids)), "id"
    result: dict[int, ShownTags] = {}
    tags_by_id: dict[int, schemas.Tag] = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        _, sub = scoped_effective_links(lambda event, chunk=chunk: getattr(event, column).in_(chunk), stage)
        query = select(
            sub.c.sound_event_annotation_id,
            sub.c.source_class,
            sub.c.stage,
            sub.c.tag_id,
            sub.c.tag_key,
            sub.c.tag_value,
            sub.c.confidence,
            sub.c.detector_tag_id,
            sub.c.key_model,
            sub.c.postprocess_revision_id,
        ).order_by(sub.c.sound_event_annotation_id, sub.c.id)
        rows = (await session.execute(query)).all()
        for event_id, cls, event_stage, tag_id, key, value, confidence, detector_tag_id, key_model, revision_id in rows:
            tag = tags_by_id.get(tag_id)
            if tag is None:
                tag = tags_by_id[tag_id] = schemas.Tag(id=tag_id, key=key, value=value)
            shown = result.setdefault(event_id, ShownTags())
            shown.tags.append(tag)
            shown.no_pass = shown.no_pass or (event_stage == "passes" and key == SPECIES_KEY and cls == "species_list")
            if confidence is not None:
                shown.confidences[tag_id] = max(confidence, shown.confidences.get(tag_id, confidence))
            shown.sources.append(
                schemas.TagSource(
                    key=key,
                    value=value,
                    source_class=cls,
                    differs_from_detector=cls in ("species_list", "passes")
                    and detector_tag_id is not None
                    and detector_tag_id != tag_id,
                    overrides_model=cls == HUMAN and bool(key_model),
                    revision_id=revision_id,
                )
            )
    return result


async def resolve_event_tags(
    session: AsyncSession,
    events: Sequence[schemas.SoundEventAnnotation],
) -> list[schemas.SoundEventAnnotation]:
    """Return copies of the events with the tags that show in the request's stage.

    Events loaded without tags (``tags`` None) stay as they are.
    """
    ids = [event.id for event in events if event.tags is not None]
    if not ids:
        return list(events)
    resolved = await load_effective_tags(session, ids)
    result = []
    for event in events:
        if event.tags is None:
            result.append(event)
            continue
        result.append(event.model_copy(update=resolved.get(event.id, ShownTags()).update()))
    return result


async def resolve_task_tags(
    session: AsyncSession,
    tasks: Sequence[schemas.AnnotationTask],
) -> list[schemas.AnnotationTask]:
    """Return copies of the tasks whose sound events carry the tags that show in the request's stage."""
    events = [event for task in tasks for event in task.sound_event_annotations or []]
    if not any(event.tags is not None for event in events):
        return list(tasks)
    resolved = await load_effective_tags(session, task_ids=[task.id for task in tasks])
    by_id = {
        event.id: event
        if event.tags is None
        else event.model_copy(update=resolved.get(event.id, ShownTags()).update())
        for event in events
    }
    return [
        task.model_copy(update={"sound_event_annotations": [by_id[event.id] for event in task.sound_event_annotations]})
        if task.sound_event_annotations
        else task
        for task in tasks
    ]


# --- JIT -----------------------------------------------------------------------------


def _uses_per_link_resolution(statement) -> bool:
    return any(
        isinstance(element, Subquery) and element.name == PER_LINK_SUBQUERY for element in visitors.iterate(statement)
    )


@sa_event.listens_for(Session, "do_orm_execute")
def _without_jit(state: ORMExecuteState):
    """Run statements with the per-link resolution (the tag filters) without JIT.

    Its per-link lookups make PostgreSQL estimate the tag filters at millions of cost
    units, so it compiles them with JIT: 250-400 ms for a filter that runs in 25-45 ms
    (sonari#151, measured on PostgreSQL 17 with 1M links). ``SET LOCAL`` before the
    statement and back to the default right after: every other query keeps JIT.

    Registered after the live-events hook of :mod:`sonari.models`, so the statement it
    runs already has that hook's criteria.
    """
    if not state.is_select or state.is_column_load or state.is_relationship_load:
        return None
    if not _uses_per_link_resolution(state.statement):
        return None
    connection = state.session.connection()
    if connection.dialect.name != "postgresql":
        return None
    connection.exec_driver_sql("SET LOCAL jit = off")
    try:
        return state.invoke_statement()
    finally:
        connection.exec_driver_sql("SET LOCAL jit TO DEFAULT")
