import type { Geometry, SoundEventAnnotation, Tag } from "@/types";

export const PASS_TAG_KEY = "pass";
export const PASS_STATE_TAG_KEY = "pass_state";

/** Labels of the pass states yolobat writes (yolobat#7/#8); other values show as they are. */
export const PASS_STATE_LABELS: Record<string, string> = {
  tracked: "Tracked call",
  buzz: "Feeding buzz",
  social: "Social call",
  buzz_unassigned: "Feeding buzz",
  social_unassigned: "Social call",
};

export const DEFAULT_TAG_VISIBILITY: TagVisibilityFilter = {
  species: true,
  passes: true,
  type: true,
};

export type TagCategory = "species" | "passes" | "type";

export type TagVisibilityFilter = {
  species: boolean;
  passes: boolean;
  type: boolean;
};

export type PassGroup = {
  passTag: Tag;
  /** The postprocess revision of the pass label: pass ids only hold within one revision. */
  revisionId: number | null;
  events: SoundEventAnnotation[];
};

export type PassContext = {
  passTag: Tag;
  events: SoundEventAnnotation[];
  index: number;
  total: number;
};

export function isPassTag(tag: Tag): boolean {
  return tag.key === PASS_TAG_KEY;
}

export function classifyTag(tag: Tag): TagCategory {
  if (tag.key === PASS_TAG_KEY || tag.key === PASS_STATE_TAG_KEY) {
    return "passes";
  }
  if (tag.key === "type") {
    return "type";
  }
  return "species";
}

export function isTagVisible(
  tag: Tag,
  visibility: TagVisibilityFilter,
): boolean {
  return visibility[classifyTag(tag)];
}

export function filterTagsByVisibility(
  tags: Tag[],
  visibility: TagVisibilityFilter,
): Tag[] {
  return tags.filter((tag) => isTagVisible(tag, visibility));
}

export function getPassTag(tags: Tag[] | null | undefined): Tag | null {
  return tags?.find(isPassTag) ?? null;
}

export function hasPassTag(tags: Tag[] | null | undefined): boolean {
  return getPassTag(tags) != null;
}

export function formatPassLabel(tag: Tag): string {
  return tag.value;
}

/** The value of the event's `pass_state` tag, if it has one. */
export function getPassState(tags: Tag[] | null | undefined): string | null {
  return tags?.find((tag) => tag.key === PASS_STATE_TAG_KEY)?.value ?? null;
}

/** "Feeding buzz", "Social call", …; `tracked` and unknown states as they are written. */
export function formatPassState(state: string): string {
  return PASS_STATE_LABELS[state] ?? state;
}

/**
 * Whether the call belongs to no pass, in the Bat passes stage.
 *
 * The backend sets `no_pass` there when the call's species comes from the species list;
 * a `*_unassigned` pass state says the same.
 */
export function isNoPass(annotation: SoundEventAnnotation): boolean {
  if (annotation.no_pass) return true;
  const state = getPassState(annotation.tags);
  return state != null && state.endsWith("_unassigned") && !hasPassTag(annotation.tags);
}

/** The postprocess revision that wrote the event's pass label (null for old or human ones). */
export function getPassRevision(
  annotation: SoundEventAnnotation,
  passTag: Tag,
): number | null {
  return (
    annotation.tag_sources?.find(
      (source) => source.key === passTag.key && source.value === passTag.value,
    )?.revision_id ?? null
  );
}

function getPassGroupKey(tag: Tag, revisionId: number | null): string {
  return `${tag.key}-${tag.value}-${revisionId ?? ""}`;
}

function comparePassValues(a: string, b: string): number {
  const aNum = Number(a);
  const bNum = Number(b);
  if (!Number.isNaN(aNum) && !Number.isNaN(bNum)) {
    return aNum - bNum;
  }
  return a.localeCompare(b);
}

function getStartTime(geometry: Geometry): number {
  switch (geometry.type) {
    case "BoundingBox":
      return geometry.coordinates[0];
    case "TimeInterval":
      return geometry.coordinates[0];
    default:
      return 0;
  }
}

function sortByStartTime(
  events: SoundEventAnnotation[],
): SoundEventAnnotation[] {
  return [...events].sort(
    (a, b) => getStartTime(a.geometry) - getStartTime(b.geometry),
  );
}

export function getPassGroups(
  annotations: SoundEventAnnotation[],
): PassGroup[] {
  const groups = new Map<string, PassGroup>();

  for (const annotation of annotations) {
    const passTag = getPassTag(annotation.tags ?? []);
    if (passTag == null) {
      continue;
    }

    const revisionId = getPassRevision(annotation, passTag);
    const key = getPassGroupKey(passTag, revisionId);
    const existing = groups.get(key);
    if (existing) {
      existing.events.push(annotation);
    } else {
      groups.set(key, { passTag, revisionId, events: [annotation] });
    }
  }

  return Array.from(groups.values())
    .map((group) => ({
      ...group,
      events: sortByStartTime(group.events),
    }))
    .sort(
      (a, b) =>
        comparePassValues(a.passTag.value, b.passTag.value) ||
        (a.revisionId ?? 0) - (b.revisionId ?? 0),
    );
}

export function getPassContext(
  annotation: SoundEventAnnotation,
  annotations: SoundEventAnnotation[],
): PassContext | null {
  const passTag = getPassTag(annotation.tags ?? []);
  if (passTag == null) {
    return null;
  }

  for (const group of getPassGroups(annotations)) {
    const index = group.events.findIndex((event) => event.id === annotation.id);
    if (index >= 0) {
      return {
        passTag: group.passTag,
        events: group.events,
        index,
        total: group.events.length,
      };
    }
  }

  return null;
}

export function getPassSiblingIds(
  annotation: SoundEventAnnotation | null | undefined,
  annotations: SoundEventAnnotation[],
): Set<number> {
  if (annotation == null) {
    return new Set();
  }

  const context = getPassContext(annotation, annotations);
  if (context == null) {
    return new Set();
  }

  return new Set(
    context.events
      .filter((event) => event.id !== annotation.id)
      .map((event) => event.id),
  );
}

export function getPassTimeRange(
  events: SoundEventAnnotation[],
): { start: number; end: number } | null {
  if (events.length === 0) {
    return null;
  }

  let start = Infinity;
  let end = -Infinity;

  for (const event of events) {
    const geometry = event.geometry;
    if (geometry.type === "BoundingBox") {
      start = Math.min(start, geometry.coordinates[0]);
      end = Math.max(end, geometry.coordinates[2]);
    } else if (geometry.type === "TimeInterval") {
      start = Math.min(start, geometry.coordinates[0]);
      end = Math.max(end, geometry.coordinates[1]);
    }
  }

  if (!Number.isFinite(start) || !Number.isFinite(end)) {
    return null;
  }

  return { start, end };
}
