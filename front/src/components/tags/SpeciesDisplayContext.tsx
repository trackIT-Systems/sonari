"use client";
/** Shows bat species tags the way the user chose (see `utils/speciesNames`). */
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useMemo } from "react";

import api from "@/app/api";
import {
  type SpeciesNames,
  tagLabel,
  tagSearchText,
} from "@/utils/speciesNames";

import type { SpeciesDisplay } from "@/types";

type SpeciesDisplayValue = { display: SpeciesDisplay; names: SpeciesNames };

const EMPTY: SpeciesNames = new Map();

// Outside the provider (tests, the login screen) tags show their stored value.
const SpeciesDisplayContext = createContext<SpeciesDisplayValue>({
  display: "scientific",
  names: EMPTY,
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
  const value = useMemo(() => ({ display, names }), [display, names]);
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

/** The text a tag is found by: its value and, for a bat, all its names. */
export function useTagSearchText(): (tag: { key: string; value: string }) => string {
  const { names } = useSpeciesDisplay();
  return useCallback((tag) => tagSearchText(tag, names), [names]);
}
