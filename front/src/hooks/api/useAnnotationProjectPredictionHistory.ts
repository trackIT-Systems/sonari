import { useQuery } from "@tanstack/react-query";

import api from "@/app/api";

/** Corrections of predictions in reviewed tasks, from the edit history. */
export default function useAnnotationProjectPredictionHistory({
  annotationProjectId,
  enabled = true,
}: {
  annotationProjectId: number;
  enabled?: boolean;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["annotation_project_prediction_history", annotationProjectId],
    queryFn: () => api.annotationProjects.getPredictionHistory(annotationProjectId),
    enabled,
    refetchOnWindowFocus: false,
  });

  return { stats: data, isLoading, error } as const;
}
