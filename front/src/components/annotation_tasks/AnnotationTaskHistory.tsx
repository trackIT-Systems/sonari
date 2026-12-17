import { useCallback, useEffect, useMemo, useState } from "react";

import type { RestorePoint } from "@/api/annotation_tasks";

import Card from "@/components/Card";
import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import { TimeIcon } from "@/components/icons";
import Loading from "@/components/Loading";
import { TIMELINE_COLORS } from "@/hooks/annotation/useTimelineDraw";
import useAnnotationTaskHistory from "@/hooks/api/useAnnotationTaskHistory";
import { STAGE_LABELS, isStage } from "@/utils/stage";
import {
  buildTimeline,
  describeStep,
  formatBounds,
  formatTags,
  geometryBounds,
  previewStep,
  stepBefore,
} from "@/utils/soundEventTimeline";

import type { AnnotationTask } from "@/types";
import type { TimelineEvent, TimelinePreview, TimelineStep } from "@/utils/soundEventTimeline";

const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "short", timeStyle: "short" });

/**
 * What reviewers changed on this task's sound events, compared with what the import
 * (for example a detector) created. Always shown under the spectrogram. In projects with
 * model stages, the first steps are the stages: Detector, Species list, Bat passes.
 *
 * "Reset to this point" puts the whole task back to the step shown.
 */
export default function AnnotationTaskHistory({
  annotationTask,
  onSelectSoundEventAnnotation,
  onPreviewChange,
  onRestore,
}: {
  annotationTask: AnnotationTask;
  /** Select an event that still exists, by id. */
  onSelectSoundEventAnnotation?: (soundEventAnnotationId: number) => void;
  /** Show a past step in the spectrogram; null shows the current events again. */
  onPreviewChange?: (preview: TimelinePreview | null) => void;
  /**
   * Put the whole task back to a step (`to`); `back` is the step it is at now, for undo.
   * Without it, the history offers no reset.
   */
  onRestore?: (to: RestorePoint, back: RestorePoint) => Promise<unknown>;
}) {
  const { history, isLoading, error } = useAnnotationTaskHistory({
    annotationTaskId: annotationTask.id,
    enabled: true,
  });

  const current = annotationTask.sound_event_annotations;
  const steps = useMemo(
    () => (history != null ? buildTimeline(current ?? [], history) : []),
    [history, current],
  );
  // Null: now. Reset when another task is shown.
  const [stepIndex, setStepIndex] = useState<number | null>(null);
  useEffect(() => setStepIndex(null), [annotationTask.id]);
  const lastIndex = steps.length - 1;
  const selected = stepIndex != null && stepIndex < lastIndex ? stepIndex : null;

  useEffect(() => {
    if (selected == null || steps[selected] == null) {
      onPreviewChange?.(null);
      return;
    }
    onPreviewChange?.(previewStep(steps[selected], current ?? [], annotationTask));
  }, [selected, steps, current, annotationTask, onPreviewChange]);
  useEffect(() => () => onPreviewChange?.(null), [onPreviewChange]);

  const existingIds = useMemo(
    () => new Set((annotationTask.sound_event_annotations ?? []).map((sea) => sea.id)),
    [annotationTask.sound_event_annotations],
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
  useEffect(() => setRestoreError(null), [annotationTask.id]);
  const handleRestore = useCallback(
    async (step: TimelineStep) => {
      const label = stepLabel(step, false);
      if (
        !window.confirm(
          `Reset every sound event of this task to “${label}”? Edits made after it are undone. ` +
            "Ctrl+Z takes the reset back.",
        )
      ) {
        return;
      }
      if (onRestore == null) return;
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

  const eventLink = (id: number | null | undefined) => {
    if (id == null) return null;
    const exists = existingIds.has(id);
    return exists && onSelectSoundEventAnnotation ? (
      <button
        type="button"
        className="font-mono text-emerald-600 hover:underline dark:text-emerald-400"
        onClick={() => onSelectSoundEventAnnotation(id)}
      >
        #{id}
      </button>
    ) : (
      <span className={`font-mono ${exists ? "" : "line-through text-stone-400"}`}>#{id}</span>
    );
  };

  return (
    <Card className="gap-2 p-3">
      <div className="flex items-center justify-between gap-2">
        <H4 className="flex items-center gap-1.5 text-sm">
          <TimeIcon className="h-4 w-4 shrink-0" />
          Edit history
        </H4>
      </div>
      {isLoading ? (
        <Loading />
      ) : error != null || history == null ? (
        <Empty padding="p-1">The edit history could not be loaded.</Empty>
      ) : history.versions.length === 0 && groups.length === 0 && history.stages.length === 0 ? (
        <Empty padding="p-1">No sound event of this task has been edited yet.</Empty>
      ) : (
        <div className="flex flex-col gap-3 text-xs">
          {steps.length > 1 && (
            <TimelineSlider
              steps={steps}
              selected={selected ?? lastIndex}
              onChange={(index) => setStepIndex(index >= lastIndex ? null : index)}
              onRestore={onRestore != null ? handleRestore : undefined}
              restoring={restoring}
            />
          )}
          {restoreError != null && <p className="text-red-600 dark:text-red-400">{restoreError}</p>}
          {imported.length > 0 && (
            <section>
              <h5 className="mb-1 font-semibold text-stone-500">Before the first edit</h5>
              <ul className="flex flex-col gap-0.5">
                {imported.map((event) => (
                  <li key={event.id} className="flex flex-wrap gap-x-1.5">
                    {event.id > 0 ? eventLink(event.id) : <span className="text-stone-400">deleted</span>}
                    <span>{formatTags(event.tags)}</span>
                    <span className="text-stone-400">
                      {formatBounds(geometryBounds(event.geometry))}
                      {event.createdBy ? ` · ${event.createdBy}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {groups.length > 0 && (
            <section>
              <h5 className="mb-1 font-semibold text-stone-500">Changes</h5>
              <ol className="flex flex-col gap-2">
                {groups.map(({ step, index, changes }) => (
                  <li key={step.editId ?? index}>
                    <div className="text-stone-400">
                      {step.time != null ? timeFormat.format(step.time) : ""}
                      {step.username ? ` · ${step.username}` : ""}
                      {step.reset ? " · reset to model label" : ""}
                      {step.restored ? " · reset to an earlier point" : ""}
                    </div>
                    <ul className="flex flex-col gap-0.5">
                      {changes.map((change, i) => (
                        <li key={`${change.eventId}-${i}`} className="flex flex-wrap gap-x-1.5">
                          {change.eventId > 0 ? eventLink(change.eventId) : null}
                          <span>{change.text}</span>
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}
    </Card>
  );
}

function stepLabel(step: TimelineStep, isNow: boolean): string {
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

function LegendSwatch({ color, dashed, label }: { color: string; dashed?: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span
        className="inline-block h-2.5 w-3.5 rounded-sm border-2"
        style={{ borderColor: color, borderStyle: dashed ? "dashed" : "solid" }}
      />
      {label}
    </span>
  );
}

/** Step through the task's edit sessions; the spectrogram shows the selected step. */
function TimelineSlider({
  steps,
  selected,
  onChange,
  onRestore,
  restoring = false,
}: {
  steps: TimelineStep[];
  selected: number;
  onChange: (index: number) => void;
  /** Put the whole task back to the step shown. */
  onRestore?: (step: TimelineStep) => void;
  restoring?: boolean;
}) {
  const lastIndex = steps.length - 1;
  const isNow = selected >= lastIndex;
  return (
    <section className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="rounded px-1.5 text-stone-500 hover:bg-stone-100 disabled:opacity-40 dark:hover:bg-stone-800"
          onClick={() => onChange(selected - 1)}
          disabled={selected <= 0}
          aria-label="Previous step"
        >
          ◀
        </button>
        <input
          type="range"
          min={0}
          max={lastIndex}
          step={1}
          value={selected}
          onChange={(e) => onChange(Number(e.target.value))}
          className="w-full accent-emerald-500"
          aria-label="Edit history step shown in the spectrogram"
        />
        <button
          type="button"
          className="rounded px-1.5 text-stone-500 hover:bg-stone-100 disabled:opacity-40 dark:hover:bg-stone-800"
          onClick={() => onChange(selected + 1)}
          disabled={isNow}
          aria-label="Next step"
        >
          ▶
        </button>
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className={isNow ? "text-stone-500" : "font-medium text-amber-700 dark:text-amber-400"}>
          {stepLabel(steps[selected], isNow)}
        </span>
        {!isNow && (
          <span className="flex shrink-0 items-center gap-3">
            {onRestore != null && (
              <button
                type="button"
                className="text-amber-700 hover:underline disabled:opacity-50 dark:text-amber-400"
                onClick={() => onRestore(steps[selected])}
                disabled={restoring}
              >
                {restoring ? "Resetting…" : "Reset to this point"}
              </button>
            )}
            <button
              type="button"
              className="text-emerald-600 hover:underline dark:text-emerald-400"
              onClick={() => onChange(lastIndex)}
            >
              Back to now
            </button>
          </span>
        )}
      </div>
      {!isNow && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-stone-500">
          <LegendSwatch color={TIMELINE_COLORS.unchanged} label="as now" />
          <LegendSwatch color={TIMELINE_COLORS.changed} label="changed later" />
          <LegendSwatch color={TIMELINE_COLORS.removedLater} dashed label="deleted later" />
          <LegendSwatch color={TIMELINE_COLORS.addedLater} dashed label="added later" />
          <span>Read-only while a past step is shown.</span>
        </div>
      )}
    </section>
  );
}
