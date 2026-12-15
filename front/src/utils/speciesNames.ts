/** How bat species tags are shown.
 *
 * Bat `species:` tags store the taxonomy code (`species:Ppip`). Each user picks
 * how species are shown (`species_display`): code, scientific, German or
 * English name. Aggregates (merged classes such as `Mmys-complex`, genus labels)
 * have no German or English name and show their scientific label instead.
 * Values the catalog doesn't know (birds, unmatched values) show as stored.
 */
import type { BatSpeciesName } from "@/api/tags";
import type { SpeciesDisplay } from "@/types";

export const SPECIES_KEY = "species";

/** Bat code → its names. */
export type SpeciesNames = ReadonlyMap<string, BatSpeciesName>;

export const SPECIES_DISPLAY_OPTIONS: { value: SpeciesDisplay; label: string; example: string }[] = [
  { value: "scientific", label: "Scientific name", example: "Pipistrellus pipistrellus" },
  { value: "de", label: "German name", example: "Zwergfledermaus" },
  { value: "en", label: "English name", example: "Common Pipistrelle" },
  { value: "code", label: "Code", example: "Ppip" },
];

export function speciesLabel(value: string, display: SpeciesDisplay, names: SpeciesNames): string {
  const entry = names.get(value);
  if (entry == null) return value;
  switch (display) {
    case "code":
      return entry.code;
    case "de":
      return entry.de || entry.scientific;
    case "en":
      return entry.en || entry.scientific;
    default:
      return entry.scientific;
  }
}

/** The text shown for a tag's value. */
export function tagLabel(
  tag: { key: string; value: string },
  display: SpeciesDisplay,
  names: SpeciesNames,
): string {
  return tag.key === SPECIES_KEY ? speciesLabel(tag.value, display, names) : tag.value;
}

/** Every name of a species tag's bat (aliases left out), for searching; else the value. */
export function tagSearchText(tag: { key: string; value: string }, names: SpeciesNames): string {
  const entry = tag.key === SPECIES_KEY ? names.get(tag.value) : undefined;
  if (entry == null) return tag.value;
  return [entry.code, entry.scientific, entry.de, entry.en].filter(Boolean).join(" ");
}
