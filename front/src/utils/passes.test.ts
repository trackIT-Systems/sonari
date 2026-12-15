import { describe, expect, it } from "vitest";

import {
  classifyTag,
  formatPassState,
  getPassContext,
  getPassGroups,
  getPassState,
  isNoPass,
} from "@/utils/passes";

import type { SoundEventAnnotation, Tag } from "@/types";

let nextTagId = 1;

function tag(key: string, value: string): Tag {
  return { id: nextTagId++, key, value } as Tag;
}

function event(
  id: number,
  start: number,
  tags: Tag[],
  options: { revision?: number | null; noPass?: boolean } = {},
): SoundEventAnnotation {
  return {
    id,
    annotation_task_id: 1,
    recording_id: 1,
    geometry_type: "BoundingBox",
    geometry: { type: "BoundingBox", coordinates: [start, 1000, start + 0.01, 2000] },
    created_by_id: "00000000-0000-0000-0000-000000000000",
    created_on: new Date(0),
    tags,
    no_pass: options.noPass ?? false,
    tag_sources: tags.map((t) => ({
      key: t.key,
      value: t.value,
      source_class: "passes",
      differs_from_detector: false,
      overrides_model: false,
      revision_id: t.key === "pass" ? (options.revision ?? null) : null,
    })),
  } as SoundEventAnnotation;
}

describe("pass tags", () => {
  it("puts pass_state tags under the Passes chip", () => {
    expect(classifyTag(tag("pass", "p1"))).toBe("passes");
    expect(classifyTag(tag("pass_state", "buzz"))).toBe("passes");
    expect(classifyTag(tag("species", "Ppip"))).toBe("species");
  });

  it("names the call type of a pass state and keeps unknown states", () => {
    expect(formatPassState("buzz")).toBe("Feeding buzz");
    expect(formatPassState("social_unassigned")).toBe("Social call");
    expect(formatPassState("something_new")).toBe("something_new");
    expect(getPassState([tag("species", "Ppip"), tag("pass_state", "tracked")])).toBe(
      "tracked",
    );
  });

  it("marks calls without a pass", () => {
    expect(isNoPass(event(1, 0, [tag("species", "Ppip")], { noPass: true }))).toBe(true);
    expect(isNoPass(event(2, 0, [tag("pass_state", "buzz_unassigned")]))).toBe(true);
    expect(isNoPass(event(3, 0, [tag("pass", "p1"), tag("pass_state", "buzz")]))).toBe(
      false,
    );
    expect(isNoPass(event(4, 0, [tag("species", "Ppip")]))).toBe(false);
  });

  it("never mixes the same pass id of two revisions", () => {
    const p1 = tag("pass", "p1");
    const events = [
      event(1, 0.2, [p1], { revision: 1 }),
      event(2, 0.1, [p1], { revision: 1 }),
      // A moved box keeps the pass label of an older revision.
      event(3, 0.15, [p1], { revision: 2 }),
    ];

    const groups = getPassGroups(events);
    expect(groups.map((g) => [g.revisionId, g.events.map((e) => e.id)])).toEqual([
      [1, [2, 1]],
      [2, [3]],
    ]);

    const context = getPassContext(events[0], events);
    expect(context?.events.map((e) => e.id)).toEqual([2, 1]);
    expect(context?.index).toBe(1);
  });
});
