import type { AxiosInstance } from "axios";

/**
 * Which stage's model labels the views show (sonari#151, #152).
 *
 * Every box exists once; only its label changes with the stage. The choice is view state:
 * the project page keeps it while the user moves between its views, and sends it with every
 * request whose answer depends on it. Without a choice the server uses the project's
 * default stage.
 */

export const STAGES = ["detector", "species_list", "passes"] as const;

export type Stage = (typeof STAGES)[number];

export const STAGE_LABELS: Record<Stage, string> = {
  detector: "Detector",
  species_list: "Species list",
  passes: "Bat passes",
};

export function isStage(value: unknown): value is Stage {
  return typeof value === "string" && (STAGES as readonly string[]).includes(value);
}

/** Requests whose labels, filters or counts follow the stage. */
const STAGE_PATHS = [
  "/api/v1/annotation_tasks/",
  "/api/v1/sound_event_annotations/",
  "/api/v1/annotation_projects/detail/species_counts/",
  "/api/v1/tags/",
];

let requestStage: Stage | null = null;

/** The stage sent with requests; null lets the server use the project's default. */
export function setRequestStage(stage: Stage | null): void {
  requestStage = stage;
}

export function getRequestStage(): Stage | null {
  return requestStage;
}

export function setupStageInterceptor(instance: AxiosInstance): void {
  instance.interceptors.request.use((config) => {
    const url = config.url ?? "";
    if (requestStage == null || !STAGE_PATHS.some((path) => url.startsWith(path))) {
      return config;
    }
    if (config.params instanceof URLSearchParams) {
      config.params.set("stage", requestStage);
    } else {
      config.params = { ...(config.params ?? {}), stage: requestStage };
    }
    return config;
  });
}
