/**
 * A task's sound events after each edit session, from their versions.
 *
 * Every edit session that changes an event first copies its state into a version (see
 * the backend's sound_event_history). An event's states are therefore its versions,
 * oldest first, then the live event (unless it was deleted). Each version knows the
 * session that replaced it, each state the session that produced it, so the state
 * after any session can be read off directly:
 *
 * - Step 0 is the import: what existed before the first recorded session.
 * - Step k is the state after the k-th session, oldest first; the last step is now.
 *
 * In a project with model stages, the import is shown as one step per stage (Detector,
 * Species list, Bat passes): the same boxes, with the tags each stage shows.
 *
 * The change log is the difference between consecutive steps.
 */
import type { SoundEventTaskHistory, SoundEventVersion } from "@/api/annotation_tasks";
import type { Geometry, SoundEventAnnotation, Tag } from "@/types";

export type Bounds = {
  start: number;
  end: number;
  low: number | null;
  high: number | null;
};

export type TimelineTag = Tag & { confidence?: number | null };

export type TimelineEvent = {
  /** Sound event id; negative for a version whose event id is unknown. */
  id: number;
  geometry: Geometry;
  tags: TimelineTag[];
  /** Owner of this state, e.g. the detector for an import. */
  createdBy: string | null;
  /** Per model stage, the tags this state shows in it. */
  stageTags?: Record<string, TimelineTag[]>;
};

export type TimelineState = Map<number, TimelineEvent>;

export type TimelineStep = {
  kind: "import" | "model" | "edit";
  editId: string | null;
  /** The stage a model step shows; null for other steps. */
  stage: string | null;
  /** When the session started; null for the import. */
  time: Date | null;
  username: string | null;
  /** The session reset events to their model labels (sonari#154). */
  reset: boolean;
  /** The session put the task back to an earlier step. */
  restored: boolean;
  state: TimelineState;
};

/** How an event at a past step differs from now. */
export type TimelineMark =
  | { status: "unchanged" }
  | { status: "changed"; geometryChanged: boolean; tagsChanged: boolean; now: Geometry }
  | { status: "removed_later" };

export type TimelinePreview = {
  /** Events of the step, shaped like sound events so tags and boxes draw as usual. */
  soundEventAnnotations: SoundEventAnnotation[];
  marks: Map<number, TimelineMark>;
  /** Geometries of events that exist now but not yet at this step. */
  addedLater: Geometry[];
};

/** One line of the change log. */
export type TimelineChange = {
  eventId: number;
  text: string;
};

const TOLERANCE = 1e-6;

function collectPoints(coordinates: unknown, into: [number, number][]): [number, number][] {
  if (
    Array.isArray(coordinates) &&
    coordinates.length === 2 &&
    typeof coordinates[0] === "number" &&
    typeof coordinates[1] === "number"
  ) {
    into.push([coordinates[0], coordinates[1]]);
  } else if (Array.isArray(coordinates)) {
    for (const item of coordinates) collectPoints(item, into);
  }
  return into;
}

/** Start, end, and low/high frequency for shapes that have one. */
export function geometryBounds(geometry: Geometry): Bounds {
  switch (geometry.type) {
    case "BoundingBox": {
      const [start, low, end, high] = geometry.coordinates as number[];
      return { start, end, low, high };
    }
    case "TimeInterval": {
      const [start, end] = geometry.coordinates as number[];
      return { start, end, low: null, high: null };
    }
    case "TimeStamp": {
      const time = geometry.coordinates as number;
      return { start: time, end: time, low: null, high: null };
    }
    default: {
      const all = collectPoints(geometry.coordinates, []);
      const times = all.map(([t]) => t);
      const freqs = all.map(([, f]) => f);
      return {
        start: Math.min(...times),
        end: Math.max(...times),
        low: Math.min(...freqs),
        high: Math.max(...freqs),
      };
    }
  }
}

function close(a: number | null, b: number | null): boolean {
  if (a == null || b == null) return a == null && b == null;
  return Math.abs(a - b) <= TOLERANCE;
}

export function sameBounds(a: Bounds, b: Bounds): boolean {
  return close(a.start, b.start) && close(a.end, b.end) && close(a.low, b.low) && close(a.high, b.high);
}

const tagKey = (tag: Tag) => `${tag.key}\u0000${tag.value}`;

function sameTags(a: Tag[], b: Tag[]): boolean {
  const keys = new Set(a.map(tagKey));
  return a.length === b.length && b.every((t) => keys.has(tagKey(t)));
}

function formatFrequency(hz: number): string {
  return hz >= 1000 ? `${(hz / 1000).toFixed(1)} kHz` : `${Math.round(hz)} Hz`;
}

export function formatBounds(bounds: Bounds): string {
  const time = `${bounds.start.toFixed(2)}–${bounds.end.toFixed(2)} s`;
  if (bounds.low == null || bounds.high == null) return time;
  return `${time}, ${formatFrequency(bounds.low)}–${formatFrequency(bounds.high)}`;
}

export function formatTags(tags: TimelineTag[]): string {
  if (tags.length === 0) return "No tags";
  return tags
    .map((tag) =>
      tag.confidence != null ? `${tag.value} (${Math.round(tag.confidence * 100)} %)` : tag.value,
    )
    .join(", ");
}

// Replacing species tags with their group is a relabel, so these keys pair with each other.
const LABEL_KEYS = new Set(["species", "group"]);

function pairable(a: string, b: string): boolean {
  return a === b || (LABEL_KEYS.has(a) && LABEL_KEYS.has(b));
}

/** A state of one event, valid from step `from` until before step `until`. */
type Span = { event: TimelineEvent; from: number; until: number };

type Session = { editId: string; time: Date; username: string | null; reset: boolean; restored: boolean };

type TagLike = { key: string; value: string; confidence?: number | null };

function timelineTags(tags: TagLike[]): TimelineTag[] {
  return tags.map((t) => ({ key: t.key, value: t.value, confidence: t.confidence }));
}

function stageTagsOf(stageTags: Record<string, TagLike[]> | null | undefined) {
  if (stageTags == null) return undefined;
  return Object.fromEntries(Object.entries(stageTags).map(([stage, tags]) => [stage, timelineTags(tags)]));
}

function versionEvent(version: SoundEventVersion, id: number): TimelineEvent {
  return {
    id,
    geometry: version.geometry as Geometry,
    tags: timelineTags(version.tags),
    createdBy: version.created_by_username ?? null,
    stageTags: stageTagsOf(version.stage_tags),
  };
}

/** Oldest first. */
function versionOrder(a: SoundEventVersion, b: SoundEventVersion): number {
  return a.superseded_on.getTime() - b.superseded_on.getTime() || a.id - b.id;
}

/** All steps from the import to now; the last step is the current state. */
export function buildTimeline(current: SoundEventAnnotation[], history: SoundEventTaskHistory): TimelineStep[] {
  const liveById = new Map(history.live.map((l) => [l.id, l]));

  // States per event: versions oldest first, then the live event.
  const lineages = new Map<number, SoundEventVersion[]>();
  for (const version of history.versions) {
    const id = version.version_of_id ?? -version.id;
    const list = lineages.get(id) ?? [];
    list.push(version);
    lineages.set(id, list);
  }
  for (const event of current) if (!lineages.has(event.id)) lineages.set(event.id, []);
  lineages.forEach((list) => list.sort(versionOrder));

  // Sessions: those that replaced a state, and those that created an event.
  const sessions = new Map<string, Session>();
  const note = (editId: string | null | undefined, time: Date, username: string | null | undefined) => {
    if (editId == null) return;
    const known = sessions.get(editId);
    if (known == null || time < known.time) {
      sessions.set(editId, {
        editId,
        time,
        username: username ?? known?.username ?? null,
        reset: known?.reset ?? false,
        restored: known?.restored ?? false,
      });
    }
  };
  for (const version of history.versions) {
    note(version.superseded_edit_id, version.superseded_on, version.superseded_by_username);
    const session = version.superseded_edit_id != null ? sessions.get(version.superseded_edit_id) : undefined;
    if (session != null && version.version_reason === "reset") session.reset = true;
    if (session != null && version.version_reason === "restored") session.restored = true;
  }
  lineages.forEach((versions, id) => {
    const first = versions[0] ?? liveById.get(id);
    if (first != null) note(first.edit_id, first.created_on, first.created_by_username);
  });
  // A session that only brought deleted events back (a restore) is known by them alone.
  for (const state of history.live) {
    if (state.edit_id != null && !sessions.has(state.edit_id)) {
      note(state.edit_id, state.created_on, state.created_by_username);
    }
  }
  const ordered = Array.from(sessions.values()).sort(
    (a, b) => a.time.getTime() - b.time.getTime() || a.editId.localeCompare(b.editId),
  );
  const stepOf = new Map(ordered.map((s, index) => [s.editId, index + 1]));
  // Versions without a known session leave no step: the import and now still differ.
  const lastStep = Math.max(ordered.length, 1);

  const spans: Span[] = [];
  const currentById = new Map(current.map((e) => [e.id, e]));
  lineages.forEach((versions, id) => {
    const live = currentById.get(id);
    const first = versions[0] ?? liveById.get(id);
    let from = first?.edit_id != null ? stepOf.get(first.edit_id) ?? 0 : 0;
    for (const version of versions) {
      // Versions without a known session end with the import.
      const until =
        version.superseded_edit_id != null ? stepOf.get(version.superseded_edit_id) ?? 1 : 1;
      if (until > from) spans.push({ event: versionEvent(version, id), from, until });
      from = Math.max(from, until);
    }
    if (live != null) {
      // An event a restore brought back exists again from the restore on.
      const producedBy = liveById.get(id)?.edit_id;
      if (producedBy != null) from = Math.max(from, stepOf.get(producedBy) ?? 0);
      spans.push({
        event: {
          id,
          geometry: live.geometry,
          tags: (live.tags ?? []).map((t) => ({ key: t.key, value: t.value })),
          createdBy: liveById.get(id)?.created_by_username ?? null,
          stageTags: stageTagsOf(liveById.get(id)?.stage_tags),
        },
        from: Math.min(from, lastStep),
        until: Infinity,
      });
    }
  });

  const stateAt = (step: number): TimelineState => {
    const state: TimelineState = new Map();
    for (const span of spans) {
      if (span.from <= step && step < span.until) state.set(span.event.id, span.event);
    }
    return state;
  };

  const imported = stateAt(0);
  const stages = history.stages ?? [];
  const steps: TimelineStep[] =
    stages.length > 0
      ? stages.map((stage) => ({
          kind: "model" as const,
          editId: null,
          stage,
          time: null,
          username: null,
          reset: false,
          restored: false,
          state: withStageTags(imported, stage),
        }))
      : [
          {
            kind: "import",
            editId: null,
            stage: null,
            time: null,
            username: null,
            reset: false,
            restored: false,
            state: imported,
          },
        ];
  for (let step = 1; step <= lastStep; step++) {
    const session = ordered[step - 1];
    steps.push({
      kind: "edit",
      editId: session?.editId ?? null,
      stage: null,
      time: session?.time ?? null,
      username: session?.username ?? null,
      reset: session?.reset ?? false,
      restored: session?.restored ?? false,
      state: stateAt(step),
    });
  }
  return steps;
}

/** The same events, with the tags they show in a model stage. */
function withStageTags(state: TimelineState, stage: string): TimelineState {
  const out: TimelineState = new Map();
  state.forEach((event, id) => {
    const tags = event.stageTags?.[stage];
    out.set(id, tags != null ? { ...event, tags } : event);
  });
  return out;
}

/**
 * The step an edit step's changes are counted from: the step before it, or for the
 * first edit the model step of the stage the task shows (else the last model step).
 */
export function stepBefore(steps: TimelineStep[], index: number, taskStage?: string | null): TimelineStep | null {
  if (index <= 0) return null;
  const previous = steps[index - 1];
  if (previous.kind !== "model") return previous;
  return steps.find((step) => step.kind === "model" && step.stage === taskStage) ?? previous;
}

/** What a step changed, compared with the step before. */
export function describeStep(before: TimelineState, after: TimelineState): TimelineChange[] {
  const changes: TimelineChange[] = [];
  const ids = Array.from(new Set([...Array.from(before.keys()), ...Array.from(after.keys())])).sort(
    (a, b) => a - b,
  );
  for (const id of ids) {
    const old = before.get(id);
    const now = after.get(id);
    if (old === now) continue;
    if (old == null && now != null) {
      changes.push({ eventId: id, text: `Created: ${formatTags(now.tags)} (${formatBounds(geometryBounds(now.geometry))})` });
      continue;
    }
    if (old != null && now == null) {
      changes.push({ eventId: id, text: `Deleted: ${formatTags(old.tags)}` });
      continue;
    }
    if (old == null || now == null) continue;

    const oldBounds = geometryBounds(old.geometry);
    const newBounds = geometryBounds(now.geometry);
    if (!sameBounds(oldBounds, newBounds)) {
      changes.push({ eventId: id, text: `Box ${formatBounds(oldBounds)} → ${formatBounds(newBounds)}` });
    }
    const removed = old.tags.filter((t) => !now.tags.some((n) => tagKey(n) === tagKey(t)));
    const added = now.tags.filter((t) => !old.tags.some((o) => tagKey(o) === tagKey(t)));
    for (const tag of removed) {
      const index = added.findIndex((a) => pairable(tag.key, a.key));
      if (index >= 0) {
        const [replacement] = added.splice(index, 1);
        const label =
          tag.key === replacement.key
            ? `${tag.key}: ${tag.value} → ${replacement.value}`
            : `${tag.key}: ${tag.value} → ${replacement.key}: ${replacement.value}`;
        changes.push({ eventId: id, text: label });
      } else {
        changes.push({ eventId: id, text: `Removed ${tag.key}: ${tag.value}` });
      }
    }
    for (const tag of added) changes.push({ eventId: id, text: `Added ${tag.key}: ${tag.value}` });
  }
  return changes;
}

/** The events of a step and how they differ from the current ones. */
export function previewStep(
  step: TimelineStep,
  current: SoundEventAnnotation[],
  annotationTask: { id: number; recording_id: number },
): TimelinePreview {
  const now = new Map(current.map((e) => [e.id, e]));
  const marks = new Map<number, TimelineMark>();
  const soundEventAnnotations: SoundEventAnnotation[] = [];

  step.state.forEach((event) => {
    const existing = now.get(event.id);
    if (existing == null) {
      marks.set(event.id, { status: "removed_later" });
    } else {
      const geometryChanged = !sameBounds(geometryBounds(event.geometry), geometryBounds(existing.geometry));
      const tagsChanged = !sameTags(event.tags, existing.tags ?? []);
      marks.set(
        event.id,
        geometryChanged || tagsChanged
          ? { status: "changed", geometryChanged, tagsChanged, now: existing.geometry }
          : { status: "unchanged" },
      );
    }
    soundEventAnnotations.push({
      ...(existing ?? {
        annotation_task_id: annotationTask.id,
        recording_id: annotationTask.recording_id,
        created_by_id: "",
        features: [],
        created_on: step.time ?? new Date(0),
      }),
      id: event.id,
      geometry: event.geometry,
      geometry_type: event.geometry.type,
      tags: event.tags.map((t) => ({ key: t.key, value: t.value })),
    } as SoundEventAnnotation);
  });

  const addedLater = current.filter((e) => !step.state.has(e.id)).map((e) => e.geometry);
  return { soundEventAnnotations, marks, addedLater };
}
