import { useMemo } from "react";

import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import { TagsIcon } from "@/components/icons";
import TagSourceMarker, { tagSourcesByTag } from "@/components/stages/TagSourceMarker";
import AddTagButton from "@/components/tags/AddTagButton";
import TagComponent, { getTagKey } from "@/components/tags/Tag";
import { filterTagsByVisibility } from "@/utils/passes";

import type { TagFilter } from "@/api/tags";
import type { SoundEventAnnotation, Tag } from "@/types";
import type { TagVisibilityFilter } from "@/utils/passes";

function NoTags() {
  return <Empty padding="p-2">No tags</Empty>;
}

export default function SoundEventAnnotationTags({
  soundEventAnnotation,
  tagFilter,
  onClickTag,
  onAddTag,
  onRemoveTag,
  tagVisibility,
  compact = false,
  showAddButton = true,
}: {
  soundEventAnnotation: SoundEventAnnotation;
  tagFilter?: TagFilter;
  onClickTag?: (tag: Tag) => void;
  onAddTag?: (tag: Tag) => void;
  onRemoveTag?: (tag: Tag) => void;
  tagVisibility?: TagVisibilityFilter;
  compact?: boolean;
  showAddButton?: boolean;
}) {
  const tags = useMemo(
    () => {
      const annotationTags = soundEventAnnotation.tags || [];
      return tagVisibility
        ? filterTagsByVisibility(annotationTags, tagVisibility)
        : annotationTags;
    },
    [soundEventAnnotation, tagVisibility],
  );
  const sources = useMemo(() => tagSourcesByTag(soundEventAnnotation), [soundEventAnnotation]);

  return (
    <div className={compact ? "flex min-w-0 max-w-full flex-col gap-1" : "flex min-w-0 max-w-full flex-col gap-2"}>
      {!compact && (
        <div className="flex min-w-0 justify-between items-center gap-2 mb-2">
          <H4 className="min-w-0 flex-1 text-center leading-tight">
            <TagsIcon className="inline-block mr-1 w-5 h-5" />
            Sound Event Annotation Tags
          </H4>
        </div>
      )}
      <div className="flex min-w-0 flex-row flex-wrap items-center gap-1">
        {tags.map((tag) => (
          <span key={getTagKey(tag)} className="inline-flex min-w-0 max-w-full items-start gap-0.5">
            <TagComponent
              tag={tag}
              onClick={() => onClickTag?.(tag)}
              onClose={onRemoveTag ? () => onRemoveTag(tag) : undefined}
              count={null}
            />
            <TagSourceMarker tag={tag} sources={sources} />
          </span>
        ))}
        {tags.length === 0 && !compact && <NoTags />}
      </div>
      {showAddButton && (
        <div className={compact ? "flex flex-row items-center" : "flex flex-row justify-center gap-4 items-center"}>
          <AddTagButton
            variant="primary"
            filter={tagFilter}
            text={compact ? "Add" : "Add tags"}
            placeholder="Add tags..."
            onAdd={onAddTag}
          />
        </div>
      )}
    </div>
  );
}
