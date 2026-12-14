import { describe, expect, it } from "vitest";

import {
  groupReplaceOptions,
  isReplaceAllTag,
  isSpeciesOfGroup,
  REPLACE_ALL_TAGS_SENTINEL,
  replaceTagsOfSoundEventAnnotation,
  soundEventAnnotationsForTagReplace,
} from "@/utils/soundEventTagReplace";
import type { SoundEventAnnotation, Tag } from "@/types";

const sea = (
  id: number,
  tags: Tag[],
): SoundEventAnnotation =>
  ({
    id,
    annotation_task_id: 1,
    recording_id: 1,
    geometry_type: "TimeInterval",
    geometry: { type: "TimeInterval", coordinates: [0, 1] },
    tags,
  }) as SoundEventAnnotation;

describe("soundEventAnnotationsForTagReplace", () => {
  const annotations = [
    sea(1, [{ key: "species", value: "a" }]),
    sea(2, []),
    sea(3, [{ key: "species", value: "b" }]),
  ];

  it("returns all annotations when old tag is null", () => {
    expect(
      soundEventAnnotationsForTagReplace(annotations, { oldTag: null }),
    ).toHaveLength(3);
  });

  it("filters by matching old tag", () => {
    const oldTag: Tag = { key: "species", value: "a" };
    const result = soundEventAnnotationsForTagReplace(annotations, { oldTag });
    expect(result.map((a) => a.id)).toEqual([1]);
  });

  it("treats all-tags sentinel as replace all", () => {
    const result = soundEventAnnotationsForTagReplace(annotations, {
      oldTag: REPLACE_ALL_TAGS_SENTINEL,
    });
    expect(result.map((a) => a.id)).toEqual([1, 3]);
  });

  it("scopes to a single annotation when provided", () => {
    const result = soundEventAnnotationsForTagReplace(annotations, {
      oldTag: null,
      scopeSoundEventAnnotation: annotations[1],
    });
    expect(result).toHaveLength(1);
    expect(result[0].id).toBe(2);
  });
});

describe("isReplaceAllTag", () => {
  it("detects the annotate UI sentinel", () => {
    expect(isReplaceAllTag(REPLACE_ALL_TAGS_SENTINEL)).toBe(true);
    expect(isReplaceAllTag({ key: "species", value: "bat" })).toBe(false);
  });
});

describe("soundEventAnnotationsForTagReplace with several selected events", () => {
  const a = sea(1, [{ key: "species", value: "a" }]);
  const b = sea(2, []);
  const c = sea(3, [{ key: "species", value: "a" }, { key: "type", value: "x" }]);
  const d = sea(4, [{ key: "species", value: "a" }]);
  const all = [a, b, c, d];
  const selected = [a, b, c];

  it("adds to every selected event, and only to those", () => {
    expect(
      soundEventAnnotationsForTagReplace(all, { oldTag: null, scopeSoundEventAnnotations: selected }),
    ).toEqual([a, b, c]);
  });

  it("replaces a tag only on the selected events that carry it", () => {
    expect(
      soundEventAnnotationsForTagReplace(all, {
        oldTag: { key: "species", value: "a" },
        scopeSoundEventAnnotations: selected,
      }),
    ).toEqual([a, c]);
  });

  it("wins over the single selected event", () => {
    expect(
      soundEventAnnotationsForTagReplace(all, {
        oldTag: null,
        scopeSoundEventAnnotation: d,
        scopeSoundEventAnnotations: selected,
      }),
    ).toEqual([a, b, c]);
  });

  it("falls back to the single selection when the list is empty", () => {
    expect(
      soundEventAnnotationsForTagReplace(all, {
        oldTag: null,
        scopeSoundEventAnnotation: d,
        scopeSoundEventAnnotations: [],
      }),
    ).toEqual([d]);
  });
});

describe("replaceTagsOfSoundEventAnnotation", () => {
  const A: Tag = { key: "species", value: "A" };
  const B: Tag = { key: "species", value: "B" };
  const same = (a: Tag, b: Tag) => a.key === b.key && a.value === b.value;

  /** Server state plus mutations that, like the real ones, check the passed sound event first. */
  function fakeServer(initial: SoundEventAnnotation[]) {
    const server = new Map(initial.map((s) => [s.id, [...(s.tags ?? [])]]));
    const result = (id: number) => sea(id, [...server.get(id)!]);
    return {
      tagsOf: (id: number) => server.get(id),
      mutations: {
        addTag: async ({ soundEventAnnotation, tag }: { soundEventAnnotation: SoundEventAnnotation; tag: Tag }) => {
          if (soundEventAnnotation.tags?.some((t) => same(t, tag))) throw new Error("Tag already exists");
          server.get(soundEventAnnotation.id)!.push(tag);
          return result(soundEventAnnotation.id);
        },
        removeTag: async ({ soundEventAnnotation, tag }: { soundEventAnnotation: SoundEventAnnotation; tag: Tag }) => {
          if (!soundEventAnnotation.tags?.some((t) => same(t, tag))) throw new Error("Tag does not exist");
          const tags = server.get(soundEventAnnotation.id)!;
          tags.splice(tags.findIndex((t) => same(t, tag)), 1);
          return result(soundEventAnnotation.id);
        },
      },
    };
  }

  it("replace all with a tag the sound event already has leaves it tagged", async () => {
    const seas = [sea(1, [A]), sea(2, [A, B]), sea(3, [B])];
    const { tagsOf, mutations } = fakeServer(seas);
    for (const s of seas) {
      await replaceTagsOfSoundEventAnnotation(s, s.tags ?? [], A, mutations);
    }
    expect(tagsOf(1)).toEqual([A]);
    expect(tagsOf(2)).toEqual([A]);
    expect(tagsOf(3)).toEqual([A]);
  });

  it("replacing a tag with itself changes nothing", async () => {
    const { tagsOf, mutations } = fakeServer([sea(1, [A])]);
    await replaceTagsOfSoundEventAnnotation(sea(1, [A]), [A], A, mutations);
    expect(tagsOf(1)).toEqual([A]);
  });

  it("still adds the new tag when the old tag is missing", async () => {
    const { tagsOf, mutations } = fakeServer([sea(1, [B])]);
    await replaceTagsOfSoundEventAnnotation(sea(1, [B]), [A], { key: "species", value: "C" }, mutations);
    expect(tagsOf(1)).toEqual([B, { key: "species", value: "C" }]);
  });
});

describe("groupReplaceOptions", () => {
  const groups = {
    Myotis: ["Myotis daubentonii", "Mdau", "Myotis mystacinus/brandtii"],
    Nyctalus: ["Nyctalus noctula"],
  };

  it("sums the counts of a group's species and leaves out empty groups", () => {
    const options = groupReplaceOptions(
      [
        { tag: { key: "species", value: "Myotis daubentonii" }, count: 2 },
        { tag: { key: "species", value: "Myotis mystacinus/brandtii" }, count: 3 },
        { tag: { key: "species", value: "Eptesicus serotinus" }, count: 5 },
      ],
      groups,
    );
    expect(options).toEqual([{ group: "Myotis", count: 5 }]);
  });

  it("matches species tags only", () => {
    expect(isSpeciesOfGroup({ key: "species", value: "Mdau" }, "Myotis", groups)).toBe(true);
    expect(isSpeciesOfGroup({ key: "group", value: "Mdau" }, "Myotis", groups)).toBe(false);
    expect(isSpeciesOfGroup({ key: "species", value: "Mdau" }, "Nyctalus", groups)).toBe(false);
  });

  it("offers nothing before the groups are loaded", () => {
    expect(groupReplaceOptions([{ tag: { key: "species", value: "Mdau" }, count: 1 }], {})).toEqual([]);
  });
});
