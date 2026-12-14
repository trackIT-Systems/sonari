import { useQuery } from "@tanstack/react-query";

import type { SpeciesGroups } from "@/api/tags";
import api from "@/app/api";

const EMPTY: SpeciesGroups = {};

/** Bat groups for "replace with group", from the bat taxonomy on the server. */
export default function useSpeciesGroups() {
  const { data } = useQuery({
    queryKey: ["species_groups"],
    queryFn: api.tags.getSpeciesGroups,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  return data ?? EMPTY;
}
