"use client";
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { type Stage, isStage, setRequestStage } from "@/utils/stage";

import type { AnnotationProject } from "@/types";

type StageValue = {
  /** The stage the views show: the user's choice, else the project's default. */
  stage: Stage;
  /** Whether the project offers a stage switch (it holds species-list or pass labels). */
  enabled: boolean;
  setStage: (stage: Stage) => void;
};

const StageContext = createContext<StageValue>({
  stage: "passes",
  enabled: false,
  setStage: () => {},
});

/** Query keys whose data follow the stage (tasks, events, tag lists, species counts). */
const STAGE_QUERY_PREFIXES = ["annotation_task", "sound_event", "annotation_project_species_counts", "tags", "index"];

export function dependsOnStage(queryKey: readonly unknown[]): boolean {
  const name = queryKey[0];
  return typeof name === "string" && STAGE_QUERY_PREFIXES.some((prefix) => name.startsWith(prefix));
}

function storageKey(projectId: number): string {
  return `sonari-stage:${projectId}`;
}

function storedStage(projectId: number): Stage | null {
  if (typeof window === "undefined") return null;
  try {
    const value = window.sessionStorage.getItem(storageKey(projectId));
    return isStage(value) ? value : null;
  } catch {
    return null;
  }
}

/**
 * Keeps the stage a user picked for one project while they move between its views, and
 * for the browser tab's session. The choice is view state; the server stores only the
 * project's default stage.
 */
export function StageProvider({
  annotationProject,
  children,
}: {
  annotationProject: AnnotationProject;
  children: ReactNode;
}) {
  const client = useQueryClient();
  const projectId = annotationProject.id;
  const enabled = annotationProject.has_stages ?? false;
  const [chosen, setChosen] = useState<Stage | null>(() => storedStage(projectId));

  useEffect(() => setChosen(storedStage(projectId)), [projectId]);

  // Set during render, so the requests the children make right away carry it.
  const explicit = enabled ? chosen : null;
  setRequestStage(explicit);
  useEffect(() => () => setRequestStage(null), []);

  const setStage = useCallback(
    (next: Stage) => {
      setChosen(next);
      setRequestStage(next);
      try {
        window.sessionStorage.setItem(storageKey(projectId), next);
      } catch {
        // sessionStorage may be unavailable (private browsing).
      }
      // Labels, filters and counts depend on the stage, but the request sends it outside
      // the query keys: refetch the queries that show them.
      client.invalidateQueries({ predicate: (query) => dependsOnStage(query.queryKey) });
    },
    [client, projectId],
  );

  const value = useMemo(
    () => ({ stage: explicit ?? annotationProject.default_stage ?? "passes", enabled, setStage }),
    [explicit, annotationProject.default_stage, enabled, setStage],
  );
  return <StageContext.Provider value={value}>{children}</StageContext.Provider>;
}

export function useStage(): StageValue {
  return useContext(StageContext);
}
