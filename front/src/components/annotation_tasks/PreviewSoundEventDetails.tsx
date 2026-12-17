import Card from "@/components/Card";
import { H4 } from "@/components/Headings";
import TagComponent, { getTagKey } from "@/components/tags/Tag";
import { filterTagsByVisibility } from "@/utils/passes";
import { formatBounds, geometryBounds } from "@/utils/soundEventTimeline";

import type { SoundEventAnnotation } from "@/types";
import type { TagVisibilityFilter } from "@/utils/passes";
import type { TimelineMark } from "@/utils/soundEventTimeline";

function markText(mark: TimelineMark | undefined): string {
  if (mark == null || mark.status === "unchanged") return "As now.";
  if (mark.status === "removed_later") return "Deleted later.";
  const what = [mark.tagsChanged ? "tags" : null, mark.geometryChanged ? "box" : null].filter(Boolean);
  return `Changed later (${what.join(" and ")}).`;
}

/** A sound event as it was at a past step of the edit history: read-only. */
export default function PreviewSoundEventDetails({
  soundEventAnnotation,
  mark,
  tagVisibility,
}: {
  soundEventAnnotation: SoundEventAnnotation;
  mark?: TimelineMark;
  tagVisibility?: TagVisibilityFilter;
}) {
  const tags = filterTagsByVisibility(soundEventAnnotation.tags ?? [], tagVisibility);
  return (
    <Card className="min-w-0 gap-2 p-3 text-sm">
      <H4 className="text-sm">
        Sound event <span className="font-mono">#{soundEventAnnotation.id}</span>{" "}
        <span className="font-normal text-amber-700 dark:text-amber-400">· at the step shown</span>
      </H4>
      <p className="text-xs text-stone-500">
        {formatBounds(geometryBounds(soundEventAnnotation.geometry))} · {markText(mark)}
      </p>
      <div className="flex flex-wrap items-center gap-1">
        {tags.length === 0 ? (
          <span className="text-xs text-stone-500">No tags</span>
        ) : (
          tags.map((tag) => <TagComponent key={getTagKey(tag)} tag={tag} count={null} />)
        )}
      </div>
      <p className="text-xs text-stone-500">Read-only. Use “Back to now” to edit.</p>
    </Card>
  );
}
