import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import Tag from "@/components/tags/Tag";
import { SpeciesDisplayProvider } from "@/components/tags/SpeciesDisplayContext";

import type { SpeciesDisplay } from "@/types";

vi.mock("@/app/api", () => ({
  default: {
    tags: {
      getBatSpeciesNames: async () => [
        { code: "Ppip", scientific: "Pipistrellus pipistrellus", de: "Zwergfledermaus", en: "Common Pipistrelle" },
      ],
    },
  },
}));

afterEach(cleanup);

function renderTag(display: SpeciesDisplay, tag = { key: "species", value: "Ppip" }) {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <SpeciesDisplayProvider display={display}>
        <Tag tag={tag} count={null} />
      </SpeciesDisplayProvider>
    </QueryClientProvider>,
  );
}

describe("Tag with a species display", () => {
  it.each([
    ["scientific", "Pipistrellus pipistrellus"],
    ["de", "Zwergfledermaus"],
    ["en", "Common Pipistrelle"],
    ["code", "Ppip"],
  ] as const)("shows species:Ppip in %s", async (display, label) => {
    renderTag(display);
    expect(await screen.findByText(label)).toBeTruthy();
  });

  it("leaves other keys alone", async () => {
    renderTag("de", { key: "type", value: "Ppip" });
    expect(await screen.findByText("Ppip")).toBeTruthy();
  });

  it("shows the stored value outside the provider", () => {
    render(<Tag tag={{ key: "species", value: "Ppip" }} count={null} />);
    expect(screen.getByText("Ppip")).toBeTruthy();
  });
});
