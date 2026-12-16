import { describe, expect, it } from "vitest";

import { canResetToModel } from "./ResetToModelButton";

import type { SoundEventAnnotation } from "@/types";

function event(owner: string, sources: { source_class: string }[] = []): SoundEventAnnotation {
  return {
    id: 1,
    created_by: { username: owner },
    tag_sources: sources.map((s) => ({ key: "species", value: "Ppip", ...s })),
  } as unknown as SoundEventAnnotation;
}

describe("canResetToModel", () => {
  it("offers a reset once a person owns the event or added a label", () => {
    expect(canResetToModel(event("yolobat"))).toBe(false);
    expect(canResetToModel(event("admin"))).toBe(true);
    expect(canResetToModel(event("yolobat", [{ source_class: "human" }]))).toBe(true);
    expect(canResetToModel(event("yolobat", [{ source_class: "passes" }]))).toBe(false);
  });
});
