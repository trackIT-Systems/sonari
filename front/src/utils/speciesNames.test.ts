import { describe, expect, it } from "vitest";

import { speciesLabel, tagLabel, tagSearchText, type SpeciesNames } from "@/utils/speciesNames";

const names: SpeciesNames = new Map([
  ["Ppip", { code: "Ppip", scientific: "Pipistrellus pipistrellus", de: "Zwergfledermaus", en: "Common Pipistrelle" }],
  ["Mmys-complex", { code: "Mmys-complex", scientific: "Myotis mystacinus/brandtii/davidii", de: "", en: "" }],
]);

describe("speciesLabel", () => {
  it("shows a bat code in each display", () => {
    expect(speciesLabel("Ppip", "scientific", names)).toBe("Pipistrellus pipistrellus");
    expect(speciesLabel("Ppip", "de", names)).toBe("Zwergfledermaus");
    expect(speciesLabel("Ppip", "en", names)).toBe("Common Pipistrelle");
    expect(speciesLabel("Ppip", "code", names)).toBe("Ppip");
  });

  it("shows the scientific label of an aggregate without German or English name", () => {
    expect(speciesLabel("Mmys-complex", "de", names)).toBe("Myotis mystacinus/brandtii/davidii");
    expect(speciesLabel("Mmys-complex", "en", names)).toBe("Myotis mystacinus/brandtii/davidii");
    expect(speciesLabel("Mmys-complex", "code", names)).toBe("Mmys-complex");
  });

  it("shows values the catalog doesn't know as stored", () => {
    expect(speciesLabel("Turdus merula", "de", names)).toBe("Turdus merula");
  });
});

describe("tagLabel", () => {
  it("only translates species tags", () => {
    expect(tagLabel({ key: "species", value: "Ppip" }, "de", names)).toBe("Zwergfledermaus");
    expect(tagLabel({ key: "group", value: "Ppip" }, "de", names)).toBe("Ppip");
  });
});

describe("tagSearchText", () => {
  it("holds every name of a bat", () => {
    expect(tagSearchText({ key: "species", value: "Ppip" }, names)).toBe(
      "Ppip Pipistrellus pipistrellus Zwergfledermaus Common Pipistrelle",
    );
    expect(tagSearchText({ key: "type", value: "social" }, names)).toBe("social");
  });
});
