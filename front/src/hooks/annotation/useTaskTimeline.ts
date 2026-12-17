import { useCallback, useEffect, useMemo, useState } from "react";

import type { RestorePoint } from "@/api/annotation_tasks";

import useAnnotationTaskHistory from "@/hooks/api/useAnnotationTaskHistory";
import { STAGE_LABELS, isStage } from "@/utils/stage";
import { buildTimeline, describeStep, previewStep, stepBefore } from "@/utils/soundEventTimeline";

import type { AnnotationTask } from "@/types";
import type { TimelineEvent, TimelineStep } from "@/utils/soundEventTimeline";

const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" });

export function formatStepTime(time: Date | null | undefined): string {
  return time != null ? timeFormat.format(time) : "";
}

/** How a step of the edit history is named in the slider and the reset dialog. */
export function stepLabel(step: TimelineStep, isNow: boolean): string {
  if (step.kind === "import") return "Import (before any recorded edit)";
  if (step.kind === "model") {
    const name = isStage(step.stage) ? STAGE_LABELS[step.stage] : step.stage;
    return `${name} (model labels, before any edit)`;
  }
  const parts = [
    step.time != null ? timeFormat.format(step.time) : null,
    step.username,
    step.reset ? "reset to model label" : null,
    step.restored ? "reset to an earlier point" : null,
  ].filter(Boolean);
  const label = parts.join(" · ");
  return isNow ? (label ? `Now (last edit: ${label})` : "Now") : `After edit: ${label}`;
}

/**
 * The edit history of a task as steps (model stages first, then edit sessions), the step
 * the user picked, and what the spectrogram and tag panels show for it. Shared by the
 * slider under the spectrogram and the change list.
 */
export default function useTaskTimeline({
  annotationTask,
  onRestore,
  enabled = true,
}: {
  annotationTask: AnnotationTask | null | undefined;
  /** Put the whole task back to `to`; `back` is the point it is at now, for undo. */
  onRestore?: (to: RestorePoint, back: RestorePoint) => Promise<unknown>;
  enabled?: boolean;
}) {
  const taskId = annotationTask?.id ?? -1;
  const { history, isLoading, error } = useAnnotationTaskHistory({
    annotationTaskId: taskId,
    enabled: enabled && annotationTask != null,
  });

  const current = annotationTask?.sound_event_annotations;
  const steps = useMemo(
    () => (history != null ? buildTimeline(current ?? [], history) : []),
    [history, current],
  );
  // Null: now. Back to now when another task is shown.
  const [stepIndex, setStepIndex] = useState<number | null>(null);
  useEffect(() => setStepIndex(null), [taskId]);
  const lastIndex = steps.length - 1;
  const selected = enabled && stepIndex != null && stepIndex < lastIndex ? stepIndex : null;

  const preview = useMemo(
    () =>
      selected != null && steps[selected] != null && annotationTask != null
        ? previewStep(steps[selected], current ?? [], annotationTask)
        : null,
    [selected, steps, current, annotationTask],
  );

  const taskStage = history?.stage ?? null;
  // What each session changed, newest first; sessions without a net change are left out.
  const groups = useMemo(
    () =>
      steps
        .map((step, index) => ({
          step,
          index,
          changes:
            step.kind === "edit" && index > 0
              ? describeStep(stepBefore(steps, index, taskStage)?.state ?? new Map(), step.state)
              : [],
        }))
        .filter((group) => group.step.editId != null && group.changes.length > 0)
        .reverse(),
    [steps, taskStage],
  );
  // The import's state of every event that was edited since, in the stage the task shows.
  const imported = useMemo(() => {
    const firstEdit = steps.findIndex((step) => step.kind === "edit");
    const base = firstEdit > 0 ? stepBefore(steps, firstEdit, taskStage) : null;
    if (base == null || steps.length < 2) return [];
    const now = steps[steps.length - 1].state;
    const differs = (event: TimelineEvent) => {
      const later = now.get(event.id);
      if (later == null) return true;
      return describeStep(new Map([[event.id, event]]), new Map([[event.id, later]])).length > 0;
    };
    return Array.from(base.state.values()).filter(differs);
  }, [steps, taskStage]);

  const [restoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  useEffect(() => setRestoreError(null), [taskId]);
  const restore = useCallback(
    async (step: TimelineStep) => {
      if (onRestore == null) return;
      const label = stepLabel(step, false);
      if (
        !window.confirm(
          `Reset every sound event of this task to “${label}”? Edits made after it are undone. ` +
            "Ctrl+Z takes the reset back.",
        )
      ) {
        return;
      }
      // Now: the last edit, in the stage the task shows. A model step changes the stage.
      const back: RestorePoint = { edit_id: steps[steps.length - 1]?.editId ?? null, stage: taskStage };
      const to: RestorePoint =
        step.kind === "model" ? { edit_id: null, stage: step.stage } : { edit_id: step.editId, stage: null };
      setRestoring(true);
      setRestoreError(null);
      try {
        await onRestore(to, back);
        setStepIndex(null);
      } catch {
        setRestoreError("The task could not be reset.");
      } finally {
        setRestoring(false);
      }
    },
    [onRestore, steps, taskStage],
  );

  return {
    history,
    isLoading,
    error,
    steps,
    lastIndex,
    /** Index of the past step shown; null while now is shown. */
    selected,
    /** Show a step; an index at or past the last step shows now. */
    setStep: useCallback(
      (index: number | null) => setStepIndex(index == null || index >= lastIndex ? null : Math.max(0, index)),
      [lastIndex],
    ),
    preview,
    taskStage,
    groups,
    imported,
    canRestore: onRestore != null,
    restore,
    restoring,
    restoreError,
  };
}

export type TaskTimeline = ReturnType<typeof useTaskTimeline>;
