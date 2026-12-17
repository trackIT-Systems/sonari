import { describe, expect, it } from "vitest";

import { tagSourceMarker } from "@/components/stages/TagSourceMarker";

describe("stage helpers", () => {
  it("marks human overrides and changed stage labels", () => {
    const base = { key: "species", value: "Mdau", differs_from_detector: false, overrides_model: false };
    expect(tagSourceMarker({ ...base, source_class: "detector" })).toBeNull();
    expect(tagSourceMarker({ ...base, source_class: "human", overrides_model: true })?.symbol).toBe("✎");
    expect(tagSourceMarker({ ...base, source_class: "species_list", differs_from_detector: true })?.symbol).toBe("≠");
    expect(tagSourceMarker(undefined)).toBeNull();
  });
});
