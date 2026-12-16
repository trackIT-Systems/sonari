import { describe, expect, it } from "vitest";

import {
  Tier,
  bestMatch,
  buildSpeciesSearchIndex,
  fold,
  matchHint,
  matchTier,
  rankTagOptions,
} from "@/utils/tagSearch";

// The same cases as back/tests/services/test_tag_search.py: server and pickers match alike.
const RULES: [string, string, Tier | null][] = [
  ["amsel", "Amsel", Tier.EXACT],
  ["Turdus merula", "turdus  merula", Tier.EXACT],
  ["zwerg", "Zwergfledermaus", Tier.PREFIX],
  ["merula", "Turdus merula", Tier.WORD],
  ["fleder", "Zwergfledermaus", Tier.INSIDE],
  ["nathusii pipistrellus", "Pipistrellus nathusii", Tier.WORDS],
  ["zwergfeldermaus", "Zwergfledermaus", Tier.TYPO],
  ["mopsfledermasu", "Mopsfledermaus", Tier.TYPO],
  ["tudrus", "Turdus merula", Tier.TYPO],
  ["barbastelus", "Barbastella barbastellus", Tier.TYPO],
  ["mause", "Mäuse", Tier.EXACT],
  ["grosser abendsegler", "Großer Abendsegler", Tier.EXACT],
  ["ppip", "Ppip", Tier.EXACT],
  ["mmys", "Mmys-complex", Tier.PREFIX],
  ["ms", "Amsel", null],
  ["am", "Amsel", Tier.PREFIX],
  ["amsl", "Amsel", Tier.TYPO],
  ["ams", "Wasseramsel", Tier.INSIDE],
  ["asm", "Amsel", null],
  ["abc", "Amsel", null],
  ["zwergfledermaus", "Mopsfledermaus", null],
];

describe("matchTier", () => {
  it.each(RULES)("%s → %s", (search, name, tier) => {
    expect(matchTier(fold(search), fold(name))).toBe(tier);
  });
});

describe("bestMatch", () => {
  it("names the name that matched", () => {
    expect(bestMatch("Amsel", ["Turdus merula", "Amsel", "Blackbird"])).toEqual({ tier: Tier.EXACT, name: "Amsel" });
    expect(bestMatch("blackbrd", ["Turdus merula", "Amsel", "Blackbird"])).toEqual({ tier: Tier.TYPO, name: "Blackbird" });
    expect(bestMatch("xyz", ["Amsel"])).toBeNull();
  });
});

const index = buildSpeciesSearchIndex([
  ["Turdus merula", "Amsel", "Common Blackbird"],
  ["Cinclus cinclus", "Wasseramsel"],
  ["Pipistrellus pipistrellus", "Ppip", "Zwergfledermaus", "Common Pipistrelle"],
  ["Barbastella barbastellus", "Bbar", "Mopsfledermaus", "Western Barbastelle", "Barbastellus barbastellus"],
]);

const tags = [
  { key: "species", value: "Wasseramsel" },
  { key: "species", value: "Turdus merula" },
  { key: "species", value: "Amsel" },
  { key: "species", value: "Ppip" },
  { key: "species", value: "Barbastellus barbastellus" },
  { key: "type", value: "social" },
];

function found(query: string): string[] {
  return rankTagOptions(query, tags, (tag) => tag, index).map((tag) => tag.value);
}

describe("rankTagOptions", () => {
  it("finds a species tag by any name of its species, best first", () => {
    expect(found("Amsel")).toEqual(["Amsel", "Turdus merula", "Wasseramsel"]);
    expect(found("merula")).toEqual(["Turdus merula", "Amsel"]);
  });

  it("finds a bat by code, German and English name, despite a typo and in any word order", () => {
    for (const query of ["Ppip", "Zwergfledermaus", "Common Pipistrelle", "Zwergfeldermaus", "pipistrellus pipistrellus"]) {
      expect(found(query)).toContain("Ppip");
    }
  });

  it("finds a tag with an old spelling by the right name", () => {
    expect(found("Mopsfledermaus")).toEqual(["Barbastellus barbastellus"]);
  });

  it("matches short searches only at the start of a word", () => {
    expect(found("ms")).toEqual([]);
    expect(found("so")).toEqual(["social"]);
  });

  it("keeps every option for an empty search", () => {
    expect(found("  ")).toHaveLength(tags.length);
  });
});

describe("matchHint", () => {
  it("names the species name the search matched when the tag shows another", () => {
    expect(matchHint("Amsel", { key: "species", value: "Turdus merula" }, "Turdus merula", index)).toBe("Amsel");
    expect(matchHint("Amsel", { key: "species", value: "Amsel" }, "Amsel", index)).toBeNull();
    // A bat shown by its German name needs no hint for that name.
    expect(matchHint("Zwergfledermaus", { key: "species", value: "Ppip" }, "Zwergfledermaus", index)).toBeNull();
    expect(matchHint("Zwergfledermaus", { key: "species", value: "Ppip" }, "Pipistrellus pipistrellus", index)).toBe(
      "Zwergfledermaus",
    );
  });
});
