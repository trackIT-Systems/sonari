"use client";
/** Shows bat species tags the way the user chose (see `utils/speciesNames`). */
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useMemo } from "react";

import api from "@/app/api";
import {
  type SpeciesNames,
  tagLabel,
} from "@/utils/speciesNames";
import {
  type SpeciesSearchIndex,
  buildSpeciesSearchIndex,
  matchHint,
  rankTagOptions,
} from "@/utils/tagSearch";

import type { SpeciesDisplay } from "@/types";

type SpeciesDisplayValue = { display: SpeciesDisplay; names: SpeciesNames; searchIndex: SpeciesSearchIndex };

const EMPTY: SpeciesNames = new Map();

// Outside the provider (tests, the login screen) tags show their stored value.
const NO_INDEX: SpeciesSearchIndex = new Map();

const SpeciesDisplayContext = createContext<SpeciesDisplayValue>({
  display: "scientific",
  names: EMPTY,
  searchIndex: NO_INDEX,
});

export function SpeciesDisplayProvider({
  display,
  children,
}: {
  display: SpeciesDisplay;
  children: ReactNode;
}) {
  const { data } = useQuery({
    queryKey: ["bat_species_names"],
    queryFn: api.tags.getBatSpeciesNames,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  const names = useMemo<SpeciesNames>(
    () => (data == null ? EMPTY : new Map(data.map((entry) => [entry.code, entry]))),
    [data],
  );
  const { data: searchNames } = useQuery({
    queryKey: ["species_search_names"],
    queryFn: api.tags.getSpeciesSearchNames,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  const searchIndex = useMemo(
    () => (searchNames == null ? NO_INDEX : buildSpeciesSearchIndex(searchNames)),
    [searchNames],
  );
  const value = useMemo(() => ({ display, names, searchIndex }), [display, names, searchIndex]);
  return <SpeciesDisplayContext.Provider value={value}>{children}</SpeciesDisplayContext.Provider>;
}

export function useSpeciesDisplay(): SpeciesDisplayValue {
  return useContext(SpeciesDisplayContext);
}

/** The text a tag's value is shown as. */
export function useTagLabel(): (tag: { key: string; value: string }) => string {
  const { display, names } = useSpeciesDisplay();
  return useCallback((tag) => tagLabel(tag, display, names), [display, names]);
}

type TagLike = { key: string; value: string };

export type TagSearch = {
  /** The options a search finds, best first (see `utils/tagSearch`). */
  rank: <T>(query: string, options: readonly T[], getTag: (option: T) => TagLike) => T[];
  /** The species name the search matched, when the tag shows another one ("Amsel → Turdus merula"). */
  hint: (query: string, tag: TagLike) => string | null;
};

/** Tag search by key, value and every catalog name of a species tag's species (sonari#160). */
export function useTagSearch(): TagSearch {
  const label = useTagLabel();
  const index = useSpeciesDisplay().searchIndex;
  return useMemo(
    () => ({
      rank: (query, options, getTag) => rankTagOptions(query, options, getTag, index),
      hint: (query, tag) => matchHint(query, tag, label(tag), index),
    }),
    [index, label],
  );
}
