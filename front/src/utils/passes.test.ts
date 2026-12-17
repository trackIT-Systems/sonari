import { describe, expect, it } from "vitest";

import {
  NO_PASS_COLOR,
  classifyTag,
  filterTagsByVisibility,
  formatPassLabel,
  formatPassState,
  getPassColor,
  getPassColors,
  getPassContext,
  getPassGroups,
  getPassState,
  isInternalTag,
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
  it("shows feeding buzz and social call with the call type", () => {
    expect(classifyTag(tag("pass_state", "buzz"))).toBe("type");
    expect(classifyTag(tag("type", "social"))).toBe("type");
    expect(classifyTag(tag("species", "Ppip"))).toBe("species");
  });

  it("never shows pass bookkeeping", () => {
    const tags = [
      tag("species", "Ppip"),
      tag("pass", "p1"),
      tag("pass_state", "tracked"),
      tag("pass_state", "buzz_unassigned"),
      tag("type", "feeding-buzz"),
    ];
    expect(tags.map(isInternalTag)).toEqual([false, true, true, true, false]);
    expect(filterTagsByVisibility(tags).map((t) => t.value)).toEqual(["Ppip", "feeding-buzz"]);
    expect(
      filterTagsByVisibility(tags, { species: false, type: true }).map((t) => t.value),
    ).toEqual(["feeding-buzz"]);
  });

  it("names passes by number", () => {
    expect(formatPassLabel(tag("pass", "p12"))).toBe("12");
    expect(formatPassLabel(tag("pass", "a"))).toBe("a");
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

  it("orders passes by number and knows the neighbouring passes", () => {
    const [p2, p10] = [tag("pass", "p2"), tag("pass", "p10")];
    const events = [
      event(1, 0.5, [p10]),
      event(2, 0.1, [p2]),
      event(3, 0.2, [p2]),
      event(4, 0.3, [tag("species", "Ppip")]),
    ];
    expect(getPassGroups(events).map((g) => g.passTag.value)).toEqual(["p2", "p10"]);

    const context = getPassContext(events[0], events);
    expect(context?.passIndex).toBe(1);
    expect(context?.passes[0].events.map((e) => e.id)).toEqual([2, 3]);
  });

  it("colors every box by its pass, and none without passes", () => {
    const p1 = tag("pass", "p1");
    const p2 = tag("pass", "p2");
    const events = [event(1, 0.1, [p1]), event(2, 0.2, [p2]), event(3, 0.3, [p1]), event(4, 0.4, [])];
    const colors = getPassColors(events);
    expect(colors.get(1)).toBe(getPassColor(0));
    expect(colors.get(3)).toBe(getPassColor(0));
    expect(colors.get(2)).toBe(getPassColor(1));
    expect(colors.get(4)).toBe(NO_PASS_COLOR);
    expect(getPassColor(0)).not.toBe(getPassColor(1));

    expect(getPassColors([event(5, 0, [tag("species", "Ppip")])]).size).toBe(0);
  });
});
