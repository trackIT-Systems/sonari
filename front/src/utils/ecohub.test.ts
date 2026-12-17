import { afterEach, describe, expect, it, vi } from "vitest";

import { getEcohubUrl } from "@/utils/ecohub";

describe("getEcohubUrl", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("is hidden for a standalone Sonari", () => {
    vi.stubEnv("NEXT_PUBLIC_ECOHUB_URL", "");
    vi.stubEnv("NEXT_PUBLIC_SONARI_FOLDER", "");
    expect(getEcohubUrl()).toBeNull();
  });

  it("points to /ecohub/ on the same site when Sonari runs under a folder", () => {
    vi.stubEnv("NEXT_PUBLIC_ECOHUB_URL", "");
    vi.stubEnv("NEXT_PUBLIC_SONARI_FOLDER", "/sonari");
    expect(getEcohubUrl()).toBe(`${window.location.origin}/ecohub/`);
  });

  it("prefers an explicit URL", () => {
    vi.stubEnv("NEXT_PUBLIC_ECOHUB_URL", "https://example.org/ecohub/");
    vi.stubEnv("NEXT_PUBLIC_SONARI_FOLDER", "/sonari");
    expect(getEcohubUrl()).toBe("https://example.org/ecohub/");
  });
});
