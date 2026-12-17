import { afterEach, describe, expect, it } from "vitest";

import { THEME_INIT_SCRIPT, applyTheme, readStoredTheme } from "@/utils/theme";

describe("theme", () => {
  afterEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
  });

  it("is light unless dark was chosen", () => {
    expect(readStoredTheme()).toBe("light");
    localStorage.setItem("ecohub-theme", "something");
    expect(readStoredTheme()).toBe("light");
    localStorage.setItem("ecohub-theme", "dark");
    expect(readStoredTheme()).toBe("dark");
  });

  it("applies and stores the theme", () => {
    applyTheme("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("ecohub-theme")).toBe("dark");
  });

  it("sets the stored theme before the first paint", () => {
    localStorage.setItem("ecohub-theme", "dark");
    new Function(THEME_INIT_SCRIPT)();
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});
