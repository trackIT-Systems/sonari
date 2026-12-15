import { describe, expect, it } from "vitest";

import { confidenceRows } from "./SoundEventAnnotationDetails";

import type { SoundEventAnnotation } from "@/types";

const label = (tag: { key: string; value: string }) => `${tag.key}=${tag.value}`;

function event(fields: Partial<SoundEventAnnotation>): SoundEventAnnotation {
  return {
    id: 1,
    annotation_task_id: 1,
    recording_id: 1,
    geometry_type: "BoundingBox",
    geometry: { type: "BoundingBox", coordinates: [0, 0, 1, 1] },
    created_by_id: "00000000-0000-0000-0000-000000000000",
    created_on: new Date(0),
    ...fields,
  } as SoundEventAnnotation;
}

describe("confidenceRows", () => {
  it("shows the confidence of each shown tag's link", () => {
    const rows = confidenceRows(
      event({
        tag_confidences: [
          { key: "species", value: "Ppip", confidence: 0.9 },
          { key: "type", value: "echolocation", confidence: 0.5 },
        ],
        features: [{ name: "detection_confidence:Ppip", value: 0.1 }],
      }),
      label,
    );
    expect(rows.map((row) => [row.label, row.value])).toEqual([
      ["species=Ppip", 0.9],
      ["type=echolocation", 0.5],
    ]);
  });

  it("falls back to the confidence features of older events", () => {
    const rows = confidenceRows(
      event({
        tag_confidences: [],
        features: [
          { name: "species_confidence:Turdus merula", value: 0.8 },
          { name: "detection_confidence:Turdus merula", value: 0.4 },
        ],
      }),
      label,
    );
    expect(rows.map((row) => [row.label, row.value])).toEqual([[null, 0.4]]);
  });
});
