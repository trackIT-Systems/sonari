"""Python API for sound event annotations."""

from typing import Iterable

from soundevent import Geometry
from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from sonari import exceptions, models, schemas
from sonari.api import common
from sonari.core.call_levels import CALL_LEVEL_FEATURE_NAMES
from sonari.api.common import BaseAPI
from sonari.services.label_resolution import HUMAN, MODEL_USERNAMES, REJECTED

__all__ = [
    "CONFIDENCE_FEATURE_NAMES",
    "ML_CONFIDENCE_USERNAMES",
    "SoundEventAnnotationAPI",
    "sound_event_annotations",
]

# Only these service users may keep ML confidence features after tag edits.
ML_CONFIDENCE_USERNAMES = frozenset({"birdedge", "yolobat"})
CONFIDENCE_FEATURE_NAMES = ("detection_confidence", "species_confidence")


#: Keys whose labels × deletes instead of rejecting: pass ids hold within one revision only.
NO_REJECTION_KEYS = frozenset({"pass", "pass_state"})

#: Keys a box holds one human label of: a new one replaces the previous one (sonari#164).
SINGLE_VALUE_KEYS = frozenset({"species", "type"})


def is_internal_tag(key: str, value: str) -> bool:
    """Tell whether a tag is pass bookkeeping only ecohub writes (sonari#164).

    The pass id and the state of a tracked call group boxes into passes; users neither
    see nor change them. Feeding buzz and social call states are ordinary labels.
    """
    return key == "pass" or (key == "pass_state" and value == "tracked")


def shown_tag_condition():
    """Return the SQL condition on ``tag`` that leaves out pass bookkeeping (sonari#164)."""
    from sqlalchemy import and_, not_, or_

    return not_(
        or_(models.Tag.key == "pass", and_(models.Tag.key == "pass_state", models.Tag.value == "tracked"))
    )


def check_user_may_change(tag, user=None) -> None:
    """Refuse a person's change to a pass bookkeeping tag (sonari#164); model users may."""
    if is_internal_tag(tag.key, tag.value) and (user is None or user.username not in MODEL_USERNAMES):
        raise ValueError(f"The tag {tag.key}:{tag.value} is written by the pass analysis and can't be changed.")


async def _model_user_ids(session: AsyncSession) -> set:
    return set(await session.scalars(select(models.User.id).where(models.User.username.in_(MODEL_USERNAMES))))


def _is_model(link, model_ids: set) -> bool:
    """Tell whether a link is a model label: by a model user, in a stage (NULL for old detector links)."""
    return link.created_by_id in model_ids and link.source_class not in (HUMAN, REJECTED)


def _is_human(link, model_ids: set) -> bool:
    return link.source_class == HUMAN or (link.source_class is None and link.created_by_id not in model_ids)


class SoundEventAnnotationAPI(
    BaseAPI[
        int,
        models.SoundEventAnnotation,
        schemas.SoundEventAnnotation,
        schemas.SoundEventAnnotationCreate,
        schemas.SoundEventAnnotationUpdate,
    ]
):
    _model = models.SoundEventAnnotation
    _schema = schemas.SoundEventAnnotation

    async def get(
        self,
        session: AsyncSession,
        pk: int,
        *,
        include_tags: bool = False,
        include_features: bool = False,
        include_created_by: bool = False,
    ) -> schemas.SoundEventAnnotation:
        """Get a sound event annotation by ID with optional relationship loading.

        Parameters
        ----------
        session
            The database session to use.
        pk
            The primary key.
        include_tags
            If True, eagerly load the tags relationship.
        include_features
            If True, eagerly load the features relationship.
        include_created_by
            If True, eagerly load the created_by relationship.

        Returns
        -------
        schemas.SoundEventAnnotation
            The sound event annotation with the given primary key.

        Raises
        ------
        NotFoundError
            If the annotation could not be found.
        """
        from sqlalchemy import select
        from sqlalchemy.orm import noload, selectinload

        # Check cache first if no relationships are requested
        if not (include_tags or include_features or include_created_by):
            if self._is_in_cache(pk):
                return self._get_from_cache(pk)

        query = select(self._model).where(self._model.id == pk)

        # Build loading options dynamically
        options = []
        if include_tags:
            options.append(selectinload(models.SoundEventAnnotation.tags))
        else:
            options.append(noload(models.SoundEventAnnotation.tags))

        if include_features:
            options.append(selectinload(models.SoundEventAnnotation.features))
        else:
            options.append(noload(models.SoundEventAnnotation.features))

        if include_created_by:
            options.append(selectinload(models.SoundEventAnnotation.created_by))
        else:
            options.append(noload(models.SoundEventAnnotation.created_by))

        query = query.options(*options)

        result = await session.execute(query)
        obj = result.unique().scalar_one_or_none()

        if obj is None:
            raise exceptions.NotFoundError(f"SoundEventAnnotation with id {pk} not found")

        data = self._schema.model_validate(obj)
        self._update_cache(data)
        return data

    async def create(
        self,
        session: AsyncSession,
        annotation_task: schemas.AnnotationTask,
        geometry: Geometry,
        created_by: schemas.SimpleUser | None = None,
        **kwargs,
    ) -> schemas.SoundEventAnnotation:
        """Create a sound event annotation.

        Parameters
        ----------
        session
            The database session.
        annotation_task
            The annotation task to add the annotation to.
        geometry
            The geometry of the sound event.
        created_by
            The user that created the annotation. Defaults to None.
        **kwargs
            Additional keyword arguments to use when creating the annotation.

        Returns
        -------
        schemas.SoundEventAnnotation
            The created sound event annotation.
        """
        return await self.create_from_data(
            session,
            annotation_task_id=annotation_task.id,
            recording_id=annotation_task.recording_id,
            geometry_type=geometry.type,
            geometry=geometry,
            created_by_id=created_by.id if created_by else None,
            **kwargs,
        )

    async def update_geometry(
        self,
        session: AsyncSession,
        sound_event_annotation: schemas.SoundEventAnnotation,
        geometry: Geometry,
    ) -> schemas.SoundEventAnnotation:
        """Update the geometry of a sound event annotation.

        Parameters
        ----------
        session
            SQLAlchemy AsyncSession.
        sound_event_annotation
            The sound event annotation to update.
        geometry
            The new geometry.

        Returns
        -------
        schemas.SoundEventAnnotation
            The updated annotation.
        """
        from sonari.services.sound_event_history import geometry_bounds

        # A moved or resized box is the user's: revisions no longer find it (§8.8).
        moved = geometry_bounds(sound_event_annotation.geometry) != geometry_bounds(geometry)
        box_index = {"detector_box_index": None} if moved else {}
        await common.update_object(
            session,
            models.SoundEventAnnotation,
            condition=models.SoundEventAnnotation.id == sound_event_annotation.id,
            geometry_type=geometry.type,
            geometry=geometry,
            **box_index,
        )

        # Call levels were measured inside the old box.
        await session.execute(
            delete(models.SoundEventAnnotationFeature).where(
                models.SoundEventAnnotationFeature.sound_event_annotation_id == sound_event_annotation.id,
                models.SoundEventAnnotationFeature.name.in_(CALL_LEVEL_FEATURE_NAMES),
            )
        )

        update = dict(geometry_type=geometry.type, geometry=geometry, **box_index)
        if sound_event_annotation.features is not None:
            update["features"] = [
                f for f in sound_event_annotation.features if f.name not in CALL_LEVEL_FEATURE_NAMES
            ]
        obj = sound_event_annotation.model_copy(update=update)
        self._update_cache(obj)
        return obj

    async def mark_as_edited_by_user(
        self,
        session: AsyncSession,
        sound_event_annotation: schemas.SoundEventAnnotation,
        user: schemas.SimpleUser,
    ) -> schemas.SoundEventAnnotation:
        """Mark a sound event annotation as edited and update ownership.

        Human edits remove machine-generated confidence features; ``birdedge`` and ``yolobat``
        may retain them. Call after geometry or tag changes.

        Parameters
        ----------
        session
            SQLAlchemy AsyncSession.
        sound_event_annotation
            The sound event annotation that was edited.
        user
            The user who made the edit.

        Returns
        -------
        schemas.SoundEventAnnotation
            The updated annotation.
        """
        retain_confidence = user.username in ML_CONFIDENCE_USERNAMES

        if sound_event_annotation.features is None:
            sound_event_annotation = await self.get(
                session,
                sound_event_annotation.id,
                include_tags=True,
                include_features=True,
            )

        if not retain_confidence:
            await session.execute(
                delete(models.SoundEventAnnotationFeature).where(
                    and_(
                        models.SoundEventAnnotationFeature.sound_event_annotation_id
                        == sound_event_annotation.id,
                        models.SoundEventAnnotationFeature.name.in_(CONFIDENCE_FEATURE_NAMES),
                    )
                )
            )
            updated_features = [
                f
                for f in (sound_event_annotation.features or [])
                if f.name not in CONFIDENCE_FEATURE_NAMES
            ]
        else:
            updated_features = list(sound_event_annotation.features or [])

        # Update created_by to current user
        await common.update_object(
            session,
            models.SoundEventAnnotation,
            condition=models.SoundEventAnnotation.id == sound_event_annotation.id,
            created_by_id=user.id,
        )

        # Create updated schema object with the new created_by info and features
        updated_annotation = sound_event_annotation.model_copy(update=dict(created_by=user, features=updated_features, tags=sound_event_annotation.tags))
        self._update_cache(updated_annotation)

        return updated_annotation

    async def add_feature(
        self,
        session: AsyncSession,
        obj: schemas.SoundEventAnnotation,
        feature: schemas.Feature,
    ) -> schemas.SoundEventAnnotation:
        """Add a feature to a sound event annotation."""
        # Check if feature already exists
        for f in obj.features:
            if f.name == feature.name:
                raise exceptions.DuplicateObjectError(f"Feature {feature.name} already exists in annotation {obj}.")

        await common.create_object(
            session,
            models.SoundEventAnnotationFeature,
            sound_event_annotation_id=obj.id,
            name=feature.name,
            value=feature.value,
        )

        obj = obj.model_copy(
            update=dict(
                features=[
                    feature,
                    *obj.features,
                ],
            )
        )
        self._update_cache(obj)
        return obj

    async def remove_feature(
        self,
        session: AsyncSession,
        obj: schemas.SoundEventAnnotation,
        feature: schemas.Feature,
    ) -> schemas.SoundEventAnnotation:
        """Remove a feature from a sound event annotation."""
        for f in obj.features:
            if f.name == feature.name:
                break
        else:
            raise exceptions.NotFoundError(f"Feature {feature} does not exist in annotation {obj}.")

        await common.delete_object(
            session,
            models.SoundEventAnnotationFeature,
            and_(
                models.SoundEventAnnotationFeature.sound_event_annotation_id == obj.id,
                models.SoundEventAnnotationFeature.name == feature.name,
            ),
        )

        obj = obj.model_copy(
            update=dict(
                features=[f for f in obj.features if f.name != feature.name],
            )
        )
        self._update_cache(obj)
        return obj

    async def add_tag(
        self,
        session: AsyncSession,
        obj: schemas.SoundEventAnnotation,
        tag: schemas.Tag,
        user: schemas.SimpleUser | None = None,
    ) -> schemas.SoundEventAnnotation:
        """Add a tag to a sound event annotation.

        Writes a human link, which wins over the model's labels of its key (§8.8). A tag
        the event already has as a human link is refused. A tag the user rejected earlier
        has its rejection deleted instead, so the model's label of that tag shows again.
        A species or type replaces the human label of that key the box had (sonari#164).
        Pass bookkeeping tags are refused.
        """
        check_user_may_change(tag, user)
        user_id = user.id if user else None

        # Load relationships needed for mark_as_edited_by_user after tag changes.
        if obj.tags is None or obj.features is None:
            obj = await self.get(session, obj.id, include_tags=True, include_features=True)

        # Safety check: even after eager loading, tags might still be None in edge cases
        existing_tags = obj.tags if obj.tags is not None else []

        links = (
            await session.execute(
                select(
                    models.SoundEventAnnotationTag.id,
                    models.SoundEventAnnotationTag.created_by_id,
                    models.SoundEventAnnotationTag.source_class,
                ).where(
                    models.SoundEventAnnotationTag.sound_event_annotation_id == obj.id,
                    models.SoundEventAnnotationTag.tag_id == tag.id,
                )
            )
        ).all()
        model_ids = await _model_user_ids(session)
        rejections = [link.id for link in links if link.source_class == REJECTED]
        if any(
            _is_human(link, model_ids) or (link.created_by_id == user_id and link.source_class is None)
            for link in links
        ):
            raise exceptions.DuplicateObjectError(f"Tag {tag} already exists in annotation {obj}.")
        replaced = await self._drop_other_human_values(session, obj.id, tag, model_ids)
        if replaced:
            existing_tags = [t for t in existing_tags if (t.key, t.value) not in replaced]
            obj = obj.model_copy(update=dict(tags=existing_tags))
        if rejections and any(_is_model(link, model_ids) for link in links):
            await session.execute(
                delete(models.SoundEventAnnotationTag).where(models.SoundEventAnnotationTag.id.in_(rejections))
            )
            self._update_cache(obj)
            return obj
        if rejections:
            await session.execute(
                delete(models.SoundEventAnnotationTag).where(models.SoundEventAnnotationTag.id.in_(rejections))
            )

        await common.create_object(
            session,
            models.SoundEventAnnotationTag,
            sound_event_annotation_id=obj.id,
            tag_id=tag.id,
            created_by_id=user_id,
        )

        if not any(t.key == tag.key and t.value == tag.value for t in existing_tags):
            obj = obj.model_copy(update=dict(tags=[tag, *existing_tags]))
        self._update_cache(obj)
        return obj

    async def _drop_other_human_values(
        self,
        session: AsyncSession,
        event_id: int,
        tag: schemas.Tag,
        model_ids: set,
    ) -> set[tuple[str, str]]:
        """Delete the event's human labels of ``tag``'s key with another value; returns them.

        Only for keys a box holds one label of (species, type). Model labels and
        rejections stay: the new human label hides the model's labels of its key anyway.
        """
        if tag.key not in SINGLE_VALUE_KEYS:
            return set()
        rows = (
            await session.execute(
                select(
                    models.SoundEventAnnotationTag.id,
                    models.SoundEventAnnotationTag.created_by_id,
                    models.SoundEventAnnotationTag.source_class,
                    models.Tag.key,
                    models.Tag.value,
                )
                .join(models.Tag, models.Tag.id == models.SoundEventAnnotationTag.tag_id)
                .where(
                    models.SoundEventAnnotationTag.sound_event_annotation_id == event_id,
                    models.Tag.key == tag.key,
                    models.Tag.id != tag.id,
                )
            )
        ).all()
        human = [row for row in rows if _is_human(row, model_ids)]
        if not human:
            return set()
        await session.execute(
            delete(models.SoundEventAnnotationTag).where(models.SoundEventAnnotationTag.id.in_([r.id for r in human]))
        )
        return {(row.key, row.value) for row in human}

    async def remove_tag(
        self,
        session: AsyncSession,
        obj: schemas.SoundEventAnnotation,
        tag: schemas.Tag,
        user: schemas.SimpleUser | None = None,
    ) -> schemas.SoundEventAnnotation:
        """Remove a tag from a sound event annotation (× on a label, §8.8).

        If the model wrote the tag and a user removes it, the model links stay and a
        rejection hides them in every stage, also when a later revision writes them again.
        The user's own human links of the tag are deleted. ``pass:`` and ``pass_state:``
        labels never get a rejection (pass ids hold within one revision only); they and
        tags with human links only are deleted as before. Pass bookkeeping tags are refused.
        """
        check_user_may_change(tag, user)
        if obj.tags is None or obj.features is None:
            obj = await self.get(session, obj.id, include_tags=True, include_features=True)

        for t in obj.tags:
            if t.key == tag.key and t.value == tag.value:
                break
        else:
            raise exceptions.NotFoundError(f"Tag {tag} does not exist in annotation {obj}.")

        links = (
            await session.execute(
                select(
                    models.SoundEventAnnotationTag.id,
                    models.SoundEventAnnotationTag.created_by_id,
                    models.SoundEventAnnotationTag.source_class,
                ).where(
                    models.SoundEventAnnotationTag.sound_event_annotation_id == obj.id,
                    models.SoundEventAnnotationTag.tag_id == tag.id,
                )
            )
        ).all()
        model_ids = await _model_user_ids(session)
        rejects = (
            user is not None
            and user.username not in MODEL_USERNAMES
            and tag.key not in NO_REJECTION_KEYS
            and any(_is_model(link, model_ids) for link in links)
        )
        if rejects:
            human = [link.id for link in links if _is_human(link, model_ids)]
            if human:
                await session.execute(
                    delete(models.SoundEventAnnotationTag).where(models.SoundEventAnnotationTag.id.in_(human))
                )
            if not any(link.source_class == REJECTED for link in links):
                await common.create_object(
                    session,
                    models.SoundEventAnnotationTag,
                    sound_event_annotation_id=obj.id,
                    tag_id=tag.id,
                    created_by_id=user.id,
                    source_class=REJECTED,
                )
            # The model links stay, so the tag stays among the event's raw tags.
            self._update_cache(obj)
            return obj

        await common.delete_object(
            session,
            models.SoundEventAnnotationTag,
            and_(
                models.SoundEventAnnotationTag.sound_event_annotation_id == obj.id,
                models.SoundEventAnnotationTag.tag_id == tag.id,
            ),
        )

        obj = obj.model_copy(
            update=dict(
                tags=[t for t in obj.tags if not (t.key == tag.key and t.value == tag.value)],
            )
        )
        self._update_cache(obj)
        return obj

    def forget_cached(self, event_ids: Iterable[int]) -> None:
        """Drop events changed by set-based SQL from the object cache."""
        cache = self._cache
        if cache is None:
            return
        for event_id in event_ids:
            cache.pop((self._model.__name__, event_id), None)

sound_event_annotations = SoundEventAnnotationAPI()
