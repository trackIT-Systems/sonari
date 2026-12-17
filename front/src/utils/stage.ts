/**
 * The model stages a box's labels pass through (sonari#151): detector, species list, bat
 * passes. Views show each task's stage, which the server resolves; the edit history lists
 * the stages as its first steps.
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
