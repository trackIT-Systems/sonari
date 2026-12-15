"""Bat ``species:`` tags store taxonomy codes (sonari#156).

Every bat ``species:`` tag, from models and from humans, whose value names a bat
of the catalog (code, scientific, German or English name, or alias, case
insensitive) gets the bat's code as its value. Misspellings are aliases in
``catalogs/bats_sonari.json`` (the taxonomy never takes them), so the catalog
covers them. Links point to the tag id, so a tag is renamed with one update.
When the code tag exists already, or two tags name the same bat, the links are
moved onto one tag: each link keeps its author, ``source_class`` and
confidence, exact duplicates are dropped.

Values that name no bat stay as they are. The report lists them with their link
counts and projects, for a decision per value.

Runs once in migration ``f3c9a2d7e1b4`` and again with ``sonari-species-codes``
whenever an ecohub host may still have written names. Idempotent. Written
against a synchronous connection, so the migration and the command share it.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import Connection, Table, and_, delete, exists, func, or_, select, update

from sonari import models
from sonari.utils.species_catalog import bat_code, find_entry, normalize_name

__all__ = [
    "LEGACY_CODES",
    "SpeciesCodeReport",
    "TagUse",
    "convert_species_tags",
    "species_tag_code",
]

logger = logging.getLogger(__name__)

SPECIES_KEY = "species"
GROUP_KEY = "group"

LEGACY_CODES: dict[str, str] = {"myotini": "Myotis"}
"""Acoustic groups that are not taxa any more (S0-u) and map to a genus code.

Myotini only holds Myotis. Nyctaloid and Pipistrelloid span several genera
(Nyctalus, Eptesicus, Vespertilio; Pipistrellus, Hypsugo) and keep their value.
"""

_tag = models.Tag.__table__
_event_tag = models.SoundEventAnnotationTag.__table__
_event = models.SoundEventAnnotation.__table__
_task_tag = models.AnnotationTaskTag.__table__
_task = models.AnnotationTask.__table__
_project = models.AnnotationProject.__table__
_preset_tag = models.TagPresetTag.__table__
_call_level_job = models.CallLevelJob.__table__


def species_tag_code(value: str) -> str | None:
    """The code a ``species:`` tag value converts to, or None if it names no bat."""
    return LEGACY_CODES.get(normalize_name(value)) or bat_code(value)


@dataclass
class TagUse:
    """A tag and how often it is used."""

    tag_id: int
    key: str
    value: str
    event_links: int = 0
    task_links: int = 0
    projects: list[str] = field(default_factory=list)

    def describe(self) -> str:
        text = f"{self.key}:{self.value} ({self.event_links} event links, {self.task_links} task links)"
        if self.projects:
            text += f"; projects: {', '.join(self.projects)}"
        return text


@dataclass
class SpeciesCodeReport:
    """What :func:`convert_species_tags` did, or would do in a dry run."""

    dry_run: bool
    renamed: list[tuple[TagUse, str]] = field(default_factory=list)
    """Tags whose value became the code."""
    merged: list[tuple[TagUse, str]] = field(default_factory=list)
    """Tags whose links moved onto the code tag; the tag was deleted."""
    links_moved: int = 0
    duplicates_removed: int = 0
    codes: list[TagUse] = field(default_factory=list)
    """``species:`` tags that already hold a code."""
    kept: list[TagUse] = field(default_factory=list)
    """``species:`` tags of the catalog that are not bats with a code (birds, legacy groups)."""
    unmatched: list[TagUse] = field(default_factory=list)
    """``species:`` tags the catalog doesn't know."""
    groups: list[TagUse] = field(default_factory=list)
    """``group:`` tags, listed for the inventory, never changed."""

    @property
    def changed(self) -> bool:
        return bool(self.renamed or self.merged)

    def format(self) -> str:
        verb = "would be" if self.dry_run else "were"
        lines = [
            f"Bat species tags to codes{' (dry run)' if self.dry_run else ''}:",
            f"  {len(self.renamed)} tags {verb} renamed, {len(self.merged)} {verb} merged into the code tag "
            f"({self.links_moved} links moved, {self.duplicates_removed} duplicate links dropped).",
        ]
        for title, items in (("Renamed", self.renamed), ("Merged", self.merged)):
            if items:
                lines.append(f"  {title}:")
                lines += [f"    {use.describe()} -> species:{code}" for use, code in items]
        for title, uses in (
            ("Already codes", self.codes),
            ("Kept (catalog entries without a bat code)", self.kept),
            ("Unmatched (decide per value)", self.unmatched),
            ("Group tags (unchanged)", self.groups),
        ):
            lines.append(f"  {title}: {len(uses)}")
            lines += [f"    {use.describe()}" for use in uses]
        return "\n".join(lines)


def _uses(conn: Connection) -> list[TagUse]:
    """``species:`` and ``group:`` tags with their link counts."""
    rows = conn.execute(
        select(_tag.c.id, _tag.c.key, _tag.c.value)
        .where(_tag.c.key.in_([SPECIES_KEY, GROUP_KEY]))
        .order_by(_tag.c.key, _tag.c.value, _tag.c.id)
    ).all()
    uses = {row.id: TagUse(row.id, row.key, row.value) for row in rows}
    if not uses:
        return []
    keyed = _tag.c.key.in_([SPECIES_KEY, GROUP_KEY])
    for tag_id, count in conn.execute(
        select(_event_tag.c.tag_id, func.count())
        .select_from(_event_tag.join(_tag, _tag.c.id == _event_tag.c.tag_id))
        .where(keyed)
        .group_by(_event_tag.c.tag_id)
    ):
        uses[tag_id].event_links = count
    for tag_id, count in conn.execute(
        select(_task_tag.c.tag_id, func.count())
        .select_from(_task_tag.join(_tag, _tag.c.id == _task_tag.c.tag_id))
        .where(keyed)
        .group_by(_task_tag.c.tag_id)
    ):
        uses[tag_id].task_links = count
    return list(uses.values())


def _add_projects(conn: Connection, uses: list[TagUse]) -> None:
    """Fill in the projects that use each tag (for the unmatched values only)."""
    if not uses:
        return
    by_id = {use.tag_id: use for use in uses}
    projects: dict[int, set[str]] = defaultdict(set)
    from_events = (
        select(_event_tag.c.tag_id, _project.c.name)
        .select_from(
            _event_tag.join(_event, _event.c.id == _event_tag.c.sound_event_annotation_id)
            .join(_task, _task.c.id == _event.c.annotation_task_id)
            .join(_project, _project.c.id == _task.c.annotation_project_id)
        )
        .where(_event_tag.c.tag_id.in_(by_id))
        .distinct()
        # Versions too: the tag is renamed on them as well.
        .execution_options(**models.INCLUDE_VERSIONS)
    )
    from_tasks = (
        select(_task_tag.c.tag_id, _project.c.name)
        .select_from(
            _task_tag.join(_task, _task.c.id == _task_tag.c.annotation_task_id).join(
                _project, _project.c.id == _task.c.annotation_project_id
            )
        )
        .where(_task_tag.c.tag_id.in_(by_id))
        .distinct()
    )
    for query in (from_events, from_tasks):
        for tag_id, name in conn.execute(query):
            projects[tag_id].add(name)
    for tag_id, names in projects.items():
        by_id[tag_id].projects = sorted(names)


def _merge_rows(
    conn: Connection,
    table: Table,
    same: list[str],
    order: str,
    source_ids: list[int],
    target_id: int,
) -> tuple[int, int]:
    """Point ``table``'s rows from the source tags to the target tag.

    A row that would equal another one afterwards (same ``same`` columns, NULLs
    equal) is deleted first: the target's row wins, then the lowest ``order``.
    Returns (rows moved, rows deleted).
    """
    other = table.alias()
    # ``=`` for NOT NULL columns: PostgreSQL uses no index for IS NOT DISTINCT FROM, and on
    # a production copy (43M links) the check then scanned every link once per link.
    duplicate = exists().where(
        *[
            other.c[col].is_not_distinct_from(table.c[col]) if table.c[col].nullable else other.c[col] == table.c[col]
            for col in same
        ],
        or_(
            other.c.tag_id == target_id,
            and_(other.c.tag_id.in_(source_ids), other.c[order] < table.c[order]),
        ),
    )
    removed = conn.execute(delete(table).where(table.c.tag_id.in_(source_ids), duplicate)).rowcount or 0
    moved = conn.execute(update(table).where(table.c.tag_id.in_(source_ids)).values(tag_id=target_id)).rowcount or 0
    return moved, removed


def _merge_tags(conn: Connection, source_ids: list[int], target_id: int) -> tuple[int, int]:
    """Move every use of the source tags onto the target tag and delete the sources."""
    moved = removed = 0
    for table, same, order in (
        (_event_tag, ["sound_event_annotation_id", "created_by_id", "source_class"], "id"),
        (_task_tag, ["annotation_task_id", "created_by_id"], "id"),
        (_preset_tag, ["tag_preset_id"], "tag_id"),
        (_call_level_job, ["annotation_project_id"], "tag_id"),
    ):
        m, r = _merge_rows(conn, table, same, order, source_ids, target_id)
        if table is _event_tag or table is _task_tag:
            moved += m
            removed += r

    # The target takes group, species and shortcut from a source if it has none.
    # Named columns only: the migration runs this against the schema of its own time.
    columns = (_tag.c.group_id, _tag.c.species_id, _tag.c.shortcut)
    target = conn.execute(select(*columns).where(_tag.c.id == target_id)).one()
    sources = conn.execute(select(*columns).where(_tag.c.id.in_(source_ids)).order_by(_tag.c.id)).all()
    values = {
        col: next((getattr(s, col) for s in sources if getattr(s, col) is not None), None)
        for col in ("group_id", "species_id", "shortcut")
        if getattr(target, col) is None
    }
    conn.execute(delete(_tag).where(_tag.c.id.in_(source_ids)))
    values = {col: value for col, value in values.items() if value is not None}
    if values:
        # After the delete: shortcuts are unique.
        conn.execute(update(_tag).where(_tag.c.id == target_id).values(**values))
    return moved, removed


def convert_species_tags(conn: Connection, *, dry_run: bool = False) -> SpeciesCodeReport:
    """Give bat ``species:`` tags their code as value; report what can't be converted.

    The caller commits (or rolls back for a dry run).
    """
    report = SpeciesCodeReport(dry_run=dry_run)
    uses = _uses(conn)

    by_code: dict[str, list[TagUse]] = defaultdict(list)
    for use in uses:
        if use.key == GROUP_KEY:
            report.groups.append(use)
            continue
        code = species_tag_code(use.value)
        if code is None:
            (report.kept if find_entry(use.value) is not None else report.unmatched).append(use)
        elif use.value == code:
            report.codes.append(use)
        else:
            by_code[code].append(use)
    _add_projects(conn, report.unmatched)

    code_tags = {use.value: use for use in report.codes}
    if not dry_run and by_code and conn.dialect.name == "postgresql":
        # Links being added to a tag that is about to be deleted wait, then fail,
        # instead of vanishing with the tag.
        ids = [use.tag_id for group in by_code.values() for use in group]
        ids += [code_tags[code].tag_id for code in by_code if code in code_tags]
        conn.execute(select(_tag.c.id).where(_tag.c.id.in_(ids)).order_by(_tag.c.id).with_for_update())

    for code in sorted(by_code):
        sources = sorted(by_code[code], key=lambda use: use.tag_id)
        target = code_tags.get(code)
        if target is None:
            target, sources = sources[0], sources[1:]
            report.renamed.append((target, code))
            if not dry_run:
                conn.execute(update(_tag).where(_tag.c.id == target.tag_id).values(value=code))
        for source in sources:
            report.merged.append((source, code))
        if sources:
            if dry_run:
                report.links_moved += sum(s.event_links + s.task_links for s in sources)
            else:
                moved, removed = _merge_tags(conn, [s.tag_id for s in sources], target.tag_id)
                report.links_moved += moved
                report.duplicates_removed += removed
    return report
