import { useMutation as useQueryMutation } from "@tanstack/react-query";
import { useCallback } from "react";
import { type AxiosError } from "axios";

import api from "@/app/api";
import useObject from "@/hooks/utils/useObject";

import type { RestorePoint } from "@/api/annotation_tasks";
import type { AnnotationTask } from "@/types";
import {
  invalidateAnnotationTaskQueries,
  scheduleAnnotationTaskQueriesInvalidation,
} from "./invalidateAnnotationTaskQueries";
import useSoundEventMutations from "./useSoundEventMutations";

export default function useAnnotationTask({
  id,
  annotationTask,
  enabled = true,
  onError,
  include_recording = false,
  include_annotation_project = false,
  include_sound_event_annotations = false,
  include_sound_event_tags = false,
  include_tags = false,
  include_notes = false,
  include_features = false,
  include_status_badges = true,
  include_status_badge_users = true,
  include_sound_event_annotation_features = false,
  include_sound_event_annotation_users = false,
  include_note_users = false,
}: {
  id: number;
  annotationTask?: AnnotationTask;
  onError?: (error: AxiosError) => void;
  enabled?: boolean;
  include_recording?: boolean;
  include_annotation_project?: boolean;
  include_sound_event_annotations?: boolean;
  include_sound_event_tags?: boolean;
  include_tags?: boolean;
  include_notes?: boolean;
  include_features?: boolean;
  include_status_badges?: boolean;
  include_status_badge_users?: boolean;
  include_sound_event_annotation_features?: boolean;
  include_sound_event_annotation_users?: boolean;
  include_note_users?: boolean;
}) {
  const { query, setData, client, useMutation, useDestruction } =
    useObject<AnnotationTask>({
      id,
      initial: annotationTask,
      name: "annotation_task",
      enabled,
      getFn: (taskId) => api.annotationTasks.get(taskId, {
        recording: include_recording,
        annotation_project: include_annotation_project,
        sound_event_annotations: include_sound_event_annotations,
        sound_event_tags: include_sound_event_tags,
        tags: include_tags,
        notes: include_notes,
        features: include_features,
        status_badges: include_status_badges,
        status_badge_users: include_status_badge_users,
        sound_event_annotation_features: include_sound_event_annotation_features,
        sound_event_annotation_users: include_sound_event_annotation_users,
        note_users: include_note_users,
      }),
      onError,
    });

  const deleteTask = useDestruction({
    mutationFn: api.annotationTasks.delete,
  });

  // The badge endpoints return the task with its badges only (they load no
  // sound events, so they stay cheap): take over just the badges. Badges are
  // set in quick succession while annotating, so the task lists, index and
  // stats are refetched once the badges pause, not after each one.
  const onBadgesChanged = useCallback(
    (updated: AnnotationTask) => {
      // Without include_status_badges the cached list is empty, not the real badges
      const before = include_status_badges
        ? client.getQueryData<AnnotationTask>(["annotation_task", updated.id])?.status_badges
        : undefined;
      client.setQueryData<AnnotationTask>(["annotation_task", updated.id], (current) =>
        current == null ? current : { ...current, status_badges: updated.status_badges },
      );
      // With the badges before, the stats can be updated here instead of counted again
      scheduleAnnotationTaskQueriesInvalidation(
        client,
        "status",
        before == null
          ? undefined
          : { taskId: updated.id, before, after: updated.status_badges ?? [] },
      );
    },
    [client, include_status_badges],
  );

  const addBadge = useMutation({
    mutationFn: api.annotationTasks.addBadge,
    withUpdate: false,
    onSuccess: onBadgesChanged,
  });

  const removeBadge = useMutation({
    mutationFn: api.annotationTasks.removeBadge,
    withUpdate: false,
    onSuccess: onBadgesChanged,
  });

  const addNote = useMutation({
    mutationFn: api.annotationTasks.addNote,
    onSuccess: () => {
      invalidateAnnotationTaskQueries(client, "note");
    },
  });

  const removeNote = useMutation({
    mutationFn: api.annotationTasks.removeNote,
    onSuccess: () => {
      invalidateAnnotationTaskQueries(client, "note");
    },
  });

  const addTag = useMutation({
    mutationFn: api.annotationTasks.addTag,
    onSuccess: () => {
      invalidateAnnotationTaskQueries(client, "task_tag");
    },
  });

  const removeTag = useMutation({
    mutationFn: api.annotationTasks.removeTag,
    onSuccess: () => {
      invalidateAnnotationTaskQueries(client, "task_tag");
    },
  });

  const {
    addSoundEventAnnotation,
    updateSoundEventAnnotation,
    removeSoundEventAnnotation,
    addTagToSoundEventAnnotation,
    removeTagFromSoundEventAnnotation,
  } = useSoundEventMutations({getData: () => query.data, setData, client, onError})

  /** Put the whole task back to a step of its history; refetches the task and its history. */
  const restoreTask = useQueryMutation({
    mutationFn: (point: RestorePoint) => api.annotationTasks.restore(id, point),
    onSuccess: async () => {
      client.invalidateQueries({ queryKey: ["sound_event_annotation"] });
      invalidateAnnotationTaskQueries(client, "sound_event");
      await client.invalidateQueries({ queryKey: ["annotation_task", id] });
    },
    onError,
  });

  return {
    ...query,
    addBadge,
    removeBadge,
    addNote,
    removeNote,
    delete: deleteTask,
    addTag,
    removeTag,
    addSoundEventAnnotation,
    updateSoundEventAnnotation,
    removeSoundEventAnnotation,
    addTagToSoundEventAnnotation,
    removeTagFromSoundEventAnnotation,
    restoreTask,
  } as const;
}
