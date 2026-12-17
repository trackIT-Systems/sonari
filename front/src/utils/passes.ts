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
  type: true,
};

export type TagCategory = "species" | "type";

export type TagVisibilityFilter = {
  species: boolean;
  type: boolean;
};

/**
 * Box colors of the passes in the Bat passes stage, in pass order (sonari#164). None is
 * green: that marks the selected box.
 */
export const PASS_COLORS = [
  "rgb(56 189 248)", // sky-400
  "rgb(244 114 182)", // pink-400
  "rgb(250 204 21)", // yellow-400
  "rgb(251 146 60)", // orange-400
  "rgb(167 139 250)", // violet-400
  "rgb(248 113 113)", // red-400
  "rgb(226 232 240)", // slate-200
  "rgb(232 121 249)", // fuchsia-400
];

/** Color of boxes without a pass, where other boxes of the task have one. */
export const NO_PASS_COLOR = "rgb(168 162 158)"; // stone-400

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
  /** All passes of the task in order, and the position of this one among them. */
  passes: PassGroup[];
  passIndex: number;
};

export function isPassTag(tag: Tag): boolean {
  return tag.key === PASS_TAG_KEY;
}

/**
 * Whether a tag is pass bookkeeping that only ecohub writes and users never see (sonari#164):
 * the pass id and the state of a tracked call. Feeding buzz and social call are labels.
 */
export function isInternalTag(tag: { key: string; value: string }): boolean {
  return (
    tag.key === PASS_TAG_KEY ||
    (tag.key === PASS_STATE_TAG_KEY && tag.value === "tracked")
  );
}

/** The tags users see: without pass bookkeeping. */
export function withoutInternalTags<T extends { key: string; value: string }>(tags: T[]): T[] {
  return tags.filter((tag) => !isInternalTag(tag));
}

/** Feeding buzz and social call states show with the call type. */
export function classifyTag(tag: Tag): TagCategory {
  if (tag.key === "type" || tag.key === PASS_STATE_TAG_KEY) {
    return "type";
  }
  return "species";
}

/** Whether a tag shows: never pass bookkeeping; otherwise as the "Show tags" chips say. */
export function isTagVisible(
  tag: Tag,
  visibility?: TagVisibilityFilter,
): boolean {
  return !isInternalTag(tag) && visibility?.[classifyTag(tag)] !== false;
}

export function filterTagsByVisibility(
  tags: Tag[],
  visibility?: TagVisibilityFilter,
): Tag[] {
  return tags.filter((tag) => isTagVisible(tag, visibility));
}

export function getPassTag(tags: Tag[] | null | undefined): Tag | null {
  return tags?.find(isPassTag) ?? null;
}

export function hasPassTag(tags: Tag[] | null | undefined): boolean {
  return getPassTag(tags) != null;
}

/** "p12" -> "12": the number users see after "Pass". */
export function formatPassLabel(tag: Tag): string {
  return tag.value.replace(/^p(?=\d+$)/, "");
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
  // p2 before p10.
  return a.localeCompare(b, undefined, { numeric: true });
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

  const passes = getPassGroups(annotations);
  for (let passIndex = 0; passIndex < passes.length; passIndex++) {
    const group = passes[passIndex];
    const index = group.events.findIndex((event) => event.id === annotation.id);
    if (index >= 0) {
      return {
        passTag: group.passTag,
        events: group.events,
        index,
        total: group.events.length,
        passes,
        passIndex,
      };
    }
  }

  return null;
}

export function getPassColor(passIndex: number): string {
  return PASS_COLORS[passIndex % PASS_COLORS.length];
}

/**
 * The box color of each event by its pass (sonari#164). Empty when no event has a pass,
 * as in the Detector and Species list stages; then boxes keep their usual color.
 */
export function getPassColors(annotations: SoundEventAnnotation[]): Map<number, string> {
  const colors = new Map<number, string>();
  const passes = getPassGroups(annotations);
  if (passes.length === 0) {
    return colors;
  }
  for (const annotation of annotations) {
    colors.set(annotation.id, NO_PASS_COLOR);
  }
  passes.forEach((group, passIndex) => {
    for (const event of group.events) {
      colors.set(event.id, getPassColor(passIndex));
    }
  });
  return colors;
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
