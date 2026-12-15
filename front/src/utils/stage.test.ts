import axios, { type InternalAxiosRequestConfig } from "axios";
import { afterEach, describe, expect, it } from "vitest";

import { dependsOnStage } from "@/components/stages/StageContext";
import { tagSourceMarker } from "@/components/stages/TagSourceMarker";

import { setRequestStage, setupStageInterceptor } from "./stage";

async function sent(url: string, params?: unknown): Promise<unknown> {
  const instance = axios.create();
  setupStageInterceptor(instance);
  let captured: unknown;
  instance.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    captured = config.params;
    return { data: null, status: 200, statusText: "OK", headers: {}, config };
  };
  await instance.get(url, { params });
  return captured;
}

describe("stage interceptor", () => {
  afterEach(() => setRequestStage(null));

  it("adds the chosen stage to requests whose labels follow it", async () => {
    setRequestStage("species_list");
    expect(await sent("/api/v1/annotation_tasks/", { limit: 10 })).toEqual({ limit: 10, stage: "species_list" });
    const search = (await sent("/api/v1/annotation_tasks/nights/stats/", new URLSearchParams("a=1"))) as URLSearchParams;
    expect(search.get("stage")).toBe("species_list");
  });

  it("leaves other requests and the project default alone", async () => {
    setRequestStage("detector");
    expect(await sent("/api/v1/spectrograms/", { a: 1 })).toEqual({ a: 1 });
    setRequestStage(null);
    expect(await sent("/api/v1/annotation_tasks/", { a: 1 })).toEqual({ a: 1 });
  });
});

describe("stage switch helpers", () => {
  it("refetches the queries that show labels, not spectrograms", () => {
    expect(dependsOnStage(["annotation_task", 1])).toBe(true);
    expect(dependsOnStage(["annotation_tasks_index", 0])).toBe(true);
    expect(dependsOnStage(["annotation_project_species_counts", 1])).toBe(true);
    expect(dependsOnStage(["spectrogram", 1])).toBe(false);
    expect(dependsOnStage(["annotation_project", 1])).toBe(false);
  });

  it("marks human overrides and changed stage labels", () => {
    const base = { key: "species", value: "Mdau", differs_from_detector: false, overrides_model: false };
    expect(tagSourceMarker({ ...base, source_class: "detector" })).toBeNull();
    expect(tagSourceMarker({ ...base, source_class: "human", overrides_model: true })?.symbol).toBe("✎");
    expect(tagSourceMarker({ ...base, source_class: "species_list", differs_from_detector: true })?.symbol).toBe("≠");
    expect(tagSourceMarker(undefined)).toBeNull();
  });
});
