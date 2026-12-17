import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SideMenu } from "@/components/navigation/SideMenu";

let pathname = "/annotation_projects";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ push: vi.fn() }),
}));

const logout = vi.fn(async () => {});
vi.mock("@/components/auth/AuthContext", () => ({ useAuth: () => ({ logout }) }));

describe("SideMenu", () => {
  beforeEach(() => {
    pathname = "/annotation_projects";
    localStorage.clear();
    document.documentElement.setAttribute("data-theme", "light");
    vi.stubEnv("NEXT_PUBLIC_ECOHUB_URL", "https://example.org/ecohub/");
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
  });

  it("starts collapsed, with the labels only for screen readers", () => {
    render(<SideMenu />);
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Pin sidebar" })).toBeNull();
    expect(screen.getByText("Annotation projects").className).toContain("sr-only");
  });

  it("links back to EcoHub", () => {
    render(<SideMenu />);
    expect(screen.getByTestId("sidebar-ecohub-link").getAttribute("href")).toBe(
      "https://example.org/ecohub/",
    );
  });

  it("hides the EcoHub link when there is no EcoHub", () => {
    vi.stubEnv("NEXT_PUBLIC_ECOHUB_URL", "");
    vi.stubEnv("NEXT_PUBLIC_SONARI_FOLDER", "");
    render(<SideMenu />);
    expect(screen.queryByTestId("sidebar-ecohub-link")).toBeNull();
  });

  it("closes an unpinned sidebar after navigating", () => {
    const { rerender } = render(<SideMenu />);
    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(screen.getByRole("button", { name: "Pin sidebar" })).toBeTruthy();
    pathname = "/export";
    act(() => rerender(<SideMenu />));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
  });

  it("keeps a pinned sidebar open across navigation and reloads", () => {
    const { rerender, unmount } = render(<SideMenu />);
    fireEvent.click(screen.getByRole("button", { name: "Expand sidebar" }));
    fireEvent.click(screen.getByRole("button", { name: "Pin sidebar" }));
    expect(localStorage.getItem("sonari-sidebar-pinned")).toBe("1");
    pathname = "/export";
    act(() => rerender(<SideMenu />));
    expect(screen.getByRole("button", { name: "Unpin sidebar" })).toBeTruthy();
    unmount();
    render(<SideMenu />);
    expect(screen.getByRole("button", { name: "Unpin sidebar" })).toBeTruthy();
  });

  it("switches dark mode from the sidebar and stores it under EcoHub's key", () => {
    render(<SideMenu />);
    const themeSwitch = screen.getByRole("switch", { name: "Dark mode" });
    expect(themeSwitch.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(themeSwitch);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("ecohub-theme")).toBe("dark");
    expect(themeSwitch.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(themeSwitch);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("signs out from the account menu", () => {
    render(<SideMenu />);
    fireEvent.click(screen.getByTestId("sidebar-user-button"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    expect(logout).toHaveBeenCalled();
    expect(screen.queryByTestId("sidebar-user-menu")).toBeNull();
  });
});
