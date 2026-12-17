import { useMemo } from "react";

import Card from "@/components/Card";
import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import { TimeIcon } from "@/components/icons";
import Loading from "@/components/Loading";
import { TIMELINE_COLORS } from "@/hooks/annotation/useTimelineDraw";
import { formatStepTime, stepLabel } from "@/hooks/annotation/useTaskTimeline";
import { formatBounds, formatTags, geometryBounds } from "@/utils/soundEventTimeline";

import type { TaskTimeline } from "@/hooks/annotation/useTaskTimeline";
import type { AnnotationTask } from "@/types";

/**
 * What reviewers changed on this task's sound events, compared with what the import
 * (for example a detector) created. Always shown under the spectrogram. The slider that
 * steps through the history is {@link TaskTimelineSlider}, right under the spectrogram.
 */
export default function AnnotationTaskHistory({
  annotationTask,
  timeline,
  onSelectSoundEventAnnotation,
}: {
  annotationTask: AnnotationTask;
  timeline: TaskTimeline;
  /** Select an event that still exists, by id. */
  onSelectSoundEventAnnotation?: (soundEventAnnotationId: number) => void;
}) {
  const { history, isLoading, error, groups, imported } = timeline;
  const existingIds = useMemo(
    () => new Set((annotationTask.sound_event_annotations ?? []).map((sea) => sea.id)),
    [annotationTask.sound_event_annotations],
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
      ) : groups.length === 0 && imported.length === 0 ? (
        <Empty padding="p-1">No sound event of this task has been edited yet.</Empty>
      ) : (
        <div className="flex flex-col gap-3 text-xs">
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
                      {formatStepTime(step.time)}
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

/**
 * Step through the task's history under the spectrogram: model stages first (Detector,
 * Species list, Bat passes), then every edit session. A past step shows read-only in the
 * spectrogram and the tag panels; "Reset to this point" puts the whole task back to it.
 */
export function TaskTimelineSlider({ timeline }: { timeline: TaskTimeline }) {
  const { steps, lastIndex, selected: selectedPast, setStep, canRestore, restore, restoring, restoreError } = timeline;
  if (steps.length < 2) return null;
  const selected = selectedPast ?? lastIndex;
  const isNow = selectedPast == null;
  return (
    <section
      aria-label="Edit history"
      className="flex flex-col gap-1.5 rounded-md border border-stone-200 bg-stone-50 px-3 py-2 text-xs dark:border-stone-700 dark:bg-stone-800"
    >
      <div className="flex items-center gap-2">
        <TimeIcon className="h-4 w-4 shrink-0 text-stone-500" aria-hidden />
        <button
          type="button"
          className="rounded px-1.5 text-stone-500 hover:bg-stone-100 disabled:opacity-40 dark:hover:bg-stone-700"
          onClick={() => setStep(selected - 1)}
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
          onChange={(e) => setStep(Number(e.target.value))}
          className="w-full accent-emerald-500"
          aria-label="Edit history step shown in the spectrogram"
        />
        <button
          type="button"
          className="rounded px-1.5 text-stone-500 hover:bg-stone-100 disabled:opacity-40 dark:hover:bg-stone-700"
          onClick={() => setStep(selected + 1)}
          disabled={isNow}
          aria-label="Next step"
        >
          ▶
        </button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={isNow ? "text-stone-500" : "font-medium text-amber-700 dark:text-amber-400"}>
          {stepLabel(steps[selected], isNow)}
        </span>
        <span className="flex shrink-0 items-center gap-3">
          {canRestore && (
            <button
              type="button"
              className="rounded border border-amber-600 px-2 py-0.5 text-amber-700 hover:bg-amber-50 disabled:cursor-not-allowed disabled:border-stone-300 disabled:text-stone-400 disabled:hover:bg-transparent dark:border-amber-500 dark:text-amber-400 dark:hover:bg-amber-950/40 dark:disabled:border-stone-600 dark:disabled:text-stone-500"
              onClick={() => restore(steps[selected])}
              disabled={isNow || restoring}
              title={isNow ? "Move the slider to an earlier step first." : "Put every sound event of this task back to this step."}
            >
              {restoring ? "Resetting…" : "Reset to this point"}
            </button>
          )}
          {!isNow && (
            <button
              type="button"
              className="text-emerald-600 hover:underline dark:text-emerald-400"
              onClick={() => setStep(null)}
            >
              Back to now
            </button>
          )}
        </span>
      </div>
      {restoreError != null && <p className="text-red-600 dark:text-red-400">{restoreError}</p>}
      {!isNow && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-stone-500">
          <LegendSwatch color={TIMELINE_COLORS.unchanged} label="as now" />
          <LegendSwatch color={TIMELINE_COLORS.changed} label="changed later" />
          <LegendSwatch color={TIMELINE_COLORS.removedLater} dashed label="deleted later" />
          <LegendSwatch color={TIMELINE_COLORS.addedLater} dashed label="added later" />
          <span>Read-only: click a box to see its tags at this step.</span>
        </div>
      )}
    </section>
  );
}
