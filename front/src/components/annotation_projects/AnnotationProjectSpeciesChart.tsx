import { useState } from "react";

import Card from "@/components/Card";
import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import Toggle from "@/components/inputs/Toggle";
import Loading from "@/components/Loading";
import { getTagKey } from "@/components/tags/Tag";
import useAnnotationProjectSpeciesCounts from "@/hooks/api/useAnnotationProjectSpeciesCounts";

import AnnotationProjectPredictionHistory from "./AnnotationProjectPredictionHistory";

import type { AnnotationProject } from "@/types";
import { useTagLabel } from "@/components/tags/SpeciesDisplayContext";

type SpeciesCount = {
  key: string;
  value: string;
  count: number;
  accepted: number;
  verified: number;
  unsure: number;
  rejected: number;
  no_status: number;
  /** Tasks with at least one sound event with this tag */
  task_count: number;
  /** Recordings with at least one sound event with this tag */
  recording_count: number;
};

function plural(count: number, singular: string, pluralForm = `${singular}s`) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

/**
 * Where a species occurs: "12 tasks", or "12 tasks · 5 recordings" when
 * recordings are split into several tasks.
 */
function occurrenceLabel({ task_count, recording_count }: SpeciesCount): string {
  const tasks = plural(task_count, "task");
  if (recording_count === task_count) return tasks;
  return `${tasks} · ${plural(recording_count, "recording")}`;
}

const STATUS_SEGMENTS = [
  {
    key: "accepted",
    label: "Accepted",
    className: "bg-emerald-500 dark:bg-emerald-400",
  },
  {
    key: "verified",
    label: "Verified",
    className: "bg-blue-500 dark:bg-blue-400",
  },
  {
    key: "unsure",
    label: "Unsure",
    className: "bg-amber-500 dark:bg-amber-400",
  },
  {
    key: "rejected",
    label: "Rejected",
    className: "bg-red-500 dark:bg-red-400",
  },
  {
    key: "no_status",
    label: "No status",
    className: "bg-stone-400 dark:bg-stone-500",
  },
] as const;

type StatusKey = (typeof STATUS_SEGMENTS)[number]["key"];

function SpeciesBarChart({ speciesCounts }: { speciesCounts: SpeciesCount[] }) {
  const tagLabel = useTagLabel();
  const maxCount = Math.max(...speciesCounts.map(({ count }) => count), 1);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-stone-500">
        {STATUS_SEGMENTS.map(({ key, label, className }) => (
          <div key={key} className="inline-flex items-center gap-1.5">
            <span className={`h-2.5 w-2.5 rounded-sm ${className}`} />
            <span>{label}</span>
          </div>
        ))}
      </div>

      <div className="space-y-3">
        {speciesCounts.map((species) => {
          const widthPercent = (species.count / maxCount) * 100;

          return (
            <div
              key={getTagKey({ key: species.key, value: species.value })}
              className="space-y-1"
            >
              <div className="flex items-baseline justify-between gap-4 text-sm">
                <span className="min-w-0 truncate text-stone-700 dark:text-stone-300">
                  <span className="font-normal text-stone-500">{species.key}</span>
                  <span className="ml-1 font-semibold italic">{tagLabel(species)}</span>
                </span>
                <span className="shrink-0 tabular-nums text-stone-500">
                  <span title="Sound events with this tag">
                    <span className="font-medium text-stone-700 dark:text-stone-300">
                      {species.count}
                    </span>{" "}
                    {species.count === 1 ? "event" : "events"}
                  </span>
                  {species.task_count > 0 && (
                    <span title="Tasks and recordings with at least one such sound event">
                      {" · "}
                      {occurrenceLabel(species)}
                    </span>
                  )}
                </span>
              </div>
              <div className="h-3 w-full rounded-full bg-stone-100 dark:bg-stone-800">
                <div
                  className="flex h-3 overflow-hidden rounded-full transition-all"
                  style={{ width: `${widthPercent}%` }}
                >
                  {STATUS_SEGMENTS.map(({ key, label, className }) => {
                    const value = species[key as StatusKey];
                    if (value <= 0) return null;
                    const segmentPercent = (value / species.count) * 100;

                    return (
                      <div
                        key={key}
                        className={`h-full ${className}`}
                        style={{ width: `${segmentPercent}%` }}
                        title={`${label}: ${value}`}
                      />
                    );
                  })}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function AnnotationProjectSpeciesChart({
  annotationProject,
}: {
  annotationProject: AnnotationProject;
}) {
  const [showCorrections, setShowCorrections] = useState(false);
  const { speciesCounts, isLoading } = useAnnotationProjectSpeciesCounts({
    annotationProjectId: annotationProject.id,
  });

  return (
    <Card>
      <div className="flex items-center justify-between gap-4">
        <H4>{showCorrections ? "Corrections of predictions" : "Species"}</H4>
        <label className="inline-flex items-center gap-2 text-sm text-stone-500">
          Correction stats
          <Toggle
            label="Show corrections of detector predictions"
            isSelected={showCorrections}
            onChange={setShowCorrections}
          />
        </label>
      </div>
      {showCorrections ? (
        <AnnotationProjectPredictionHistory annotationProjectId={annotationProject.id} />
      ) : isLoading && speciesCounts.length === 0 ? (
        <Loading />
      ) : speciesCounts.length === 0 ? (
        <Empty padding="p-2">
          No species tags have been added to sound events in this project yet.
        </Empty>
      ) : (
        <SpeciesBarChart speciesCounts={speciesCounts} />
      )}
    </Card>
  );
}
