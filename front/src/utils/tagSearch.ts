/**
 * How a search text matches a tag or species name (sonari#160).
 *
 * The same rules as the server's tag search (`back/src/sonari/utils/tag_search.py`);
 * keep both in step, and their test cases too.
 *
 * Both sides are folded: lower case, accents dropped (ä → a), ß → ss, punctuation as
 * spaces. A name matches in one of these tiers, best first:
 * - EXACT: the whole name ("amsel" → "Amsel")
 * - PREFIX: the start of the name ("zwerg" → "Zwergfledermaus")
 * - WORD: the start of a later word ("merula" → "Turdus merula")
 * - INSIDE: inside a word ("fleder" → "Zwergfledermaus"), from 3 letters on
 * - WORDS: every word of the search starts a word of the name, in any order
 * - TYPO: one wrong, missing, extra or swapped letter (two from 8 letters on),
 *   from 4 letters on
 *
 * A tag is found by its key, its value and, for a species tag, every name of its
 * species in the catalog, aliases and old spellings included. On a tie its own key or
 * value ranks before a species name.
 */

export enum Tier {
  EXACT = 0,
  PREFIX = 1,
  WORD = 2,
  INSIDE = 3,
  WORDS = 4,
  TYPO = 5,
}

export const MIN_INSIDE = 3;
export const MIN_TYPO = 4;
export const TWO_TYPOS_FROM = 8;

export function fold(text: string): string {
  return text
    .toLowerCase()
    .replace(/ß/g, "ss")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^0-9a-z]+/g, " ")
    .trim()
    .split(" ")
    .filter(Boolean)
    .join(" ");
}

function typosAllowed(query: string): number {
  if (query.length < MIN_TYPO) return 0;
  return query.length >= TWO_TYPOS_FROM ? 2 : 1;
}

/** Whether `a` and `b` differ by at most `limit` edits (adjacent swaps count as one). */
function within(a: string, b: string, limit: number): boolean {
  if (Math.abs(a.length - b.length) > limit) return false;
  let previous2: number[] = [];
  let previous = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const current = [i, ...new Array<number>(b.length).fill(0)];
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      current[j] = Math.min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        current[j] = Math.min(current[j], previous2[j - 2] + 1);
      }
    }
    // A swap reaches back two rows, so stop only when two rows in a row are over.
    if (Math.min(...current) > limit && Math.min(...previous) > limit) return false;
    previous2 = previous;
    previous = current;
  }
  return previous[b.length] <= limit;
}

/** How a folded search matches a folded name, or null. */
export function matchTier(query: string, name: string, { typos = true } = {}): Tier | null {
  if (!query || !name) return null;
  if (name === query) return Tier.EXACT;
  if (name.startsWith(query)) return Tier.PREFIX;
  const words = name.split(" ");
  if (words.slice(1).some((word) => word.startsWith(query))) return Tier.WORD;
  if (query.length >= MIN_INSIDE && name.includes(query)) return Tier.INSIDE;
  const parts = query.split(" ");
  if (parts.length > 1 && parts.every((part) => words.some((word) => word.startsWith(part)))) {
    return Tier.WORDS;
  }
  const limit = typos ? typosAllowed(query) : 0;
  if (limit) {
    const whole = [name, ...words];
    // While typing, the search is the start of the name: compare it with a start as long.
    const starts = whole.filter((target) => target.length > query.length).map((target) => target.slice(0, query.length));
    if ([...whole, ...starts].some((target) => within(query, target, limit))) return Tier.TYPO;
  }
  return null;
}

/** The best tier among `names` and the name that reached it (the first one on a tie). */
export function bestMatch(query: string, names: readonly string[]): { tier: Tier; name: string } | null {
  const folded = fold(query);
  let best: { tier: Tier; name: string } | null = null;
  for (const name of names) {
    const tier = matchTier(folded, fold(name));
    if (tier != null && (best == null || tier < best.tier)) {
      best = { tier, name };
      if (tier === Tier.EXACT) break;
    }
  }
  return best;
}

/** Folded name → every name of its species (scientific first), from the catalog. */
export type SpeciesSearchIndex = ReadonlyMap<string, readonly string[]>;

export function buildSpeciesSearchIndex(species: readonly (readonly string[])[]): SpeciesSearchIndex {
  const index = new Map<string, readonly string[]>();
  for (const names of species) {
    for (const name of names) {
      const key = fold(name);
      if (!index.has(key)) index.set(key, names);
    }
  }
  return index;
}

export type TagMatch = {
  tier: Tier;
  /** The text that matched: the tag's key or value, or a name of its species. */
  name: string;
  /** Whether a name of the tag's species matched, not the tag's own key or value. */
  bySpecies: boolean;
};

/** How a search matches a tag; for a species tag, any name of its species counts too. */
export function matchTag(
  query: string,
  tag: { key: string; value: string },
  index: SpeciesSearchIndex,
): TagMatch | null {
  const folded = fold(query);
  if (!folded) return null;
  let best: TagMatch | null = null;
  const consider = (name: string, bySpecies: boolean, typos: boolean) => {
    const tier = matchTier(folded, fold(name), { typos });
    if (tier == null) return;
    if (best == null || tier < best.tier || (tier === best.tier && best.bySpecies && !bySpecies)) {
      best = { tier, name, bySpecies };
    }
  };
  // Like the server: a tag's own key and value match without typos.
  consider(tag.value, false, false);
  consider(tag.key, false, false);
  for (const name of index.get(fold(tag.value)) ?? []) consider(name, true, true);
  return best;
}

/** Options the search finds, best first; ties keep their order. */
export function rankTagOptions<T>(
  query: string,
  options: readonly T[],
  getTag: (option: T) => { key: string; value: string },
  index: SpeciesSearchIndex,
): T[] {
  if (!fold(query)) return [...options];
  return options
    .map((option, position) => ({ option, position, match: matchTag(query, getTag(option), index) }))
    .filter((entry): entry is { option: T; position: number; match: TagMatch } => entry.match != null)
    .sort(
      (a, b) =>
        a.match.tier - b.match.tier
        || Number(a.match.bySpecies) - Number(b.match.bySpecies)
        || a.position - b.position,
    )
    .map((entry) => entry.option);
}

/**
 * The name to show next to a found tag ("Amsel → Turdus merula"), when the search
 * matched a name other than the one the tag shows.
 */
export function matchHint(
  query: string,
  tag: { key: string; value: string },
  shownAs: string,
  index: SpeciesSearchIndex,
): string | null {
  const match = matchTag(query, tag, index);
  if (match == null || !match.bySpecies) return null;
  return fold(match.name) === fold(shownAs) ? null : match.name;
}
