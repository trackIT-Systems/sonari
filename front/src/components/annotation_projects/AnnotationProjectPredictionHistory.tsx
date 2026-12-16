import Empty from "@/components/Empty";
import Loading from "@/components/Loading";
import useAnnotationProjectPredictionHistory from "@/hooks/api/useAnnotationProjectPredictionHistory";

import { CorrectionOutcomes } from "./AnnotationProjectCorrectionsChart";

/** Corrections of predictions in the project's reviewed tasks, from the edit history. */
export default function AnnotationProjectPredictionHistory({
  annotationProjectId,
}: {
  annotationProjectId: number;
}) {
  const { stats, isLoading, error } = useAnnotationProjectPredictionHistory({
    annotationProjectId,
  });

  if (isLoading) return <Loading />;
  if (error != null || stats == null) {
    return <Empty padding="p-2">The correction stats could not be loaded.</Empty>;
  }

  if (stats.reviewed_tasks === 0) {
    return (
      <Empty padding="p-2">
        No tasks are completed or verified yet. Corrections are compared on reviewed tasks only.
      </Empty>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-xs text-stone-500">
        {stats.reviewed_tasks} completed or verified {stats.reviewed_tasks === 1 ? "task" : "tasks"} ·{" "}
        {stats.predicted_events} predicted sound events · {stats.edited_events} changed by reviewers
      </p>
      <CorrectionOutcomes
        species={stats.species}
        added={stats.added}
        emptyMessage="The reviewed tasks hold no predicted sound events."
      />
    </div>
  );
}
