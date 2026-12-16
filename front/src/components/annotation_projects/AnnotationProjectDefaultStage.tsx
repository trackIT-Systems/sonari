import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import toast from "react-hot-toast";

import api from "@/app/api";
import Card from "@/components/Card";
import { H3 } from "@/components/Headings";
import { SELECT_CLASS } from "@/components/tags/management/TagsTab";
import { apiErrorMessage } from "@/hooks/api/useTagManagement";
import { STAGES, STAGE_LABELS, type Stage } from "@/utils/stage";

import type { AnnotationProject } from "@/types";

/** The stage whose labels the project shows when a user picks none (sonari#152). */
export default function AnnotationProjectDefaultStage({
  annotationProject,
}: {
  annotationProject: AnnotationProject;
}) {
  const client = useQueryClient();
  const [value, setValue] = useState<Stage>(annotationProject.default_stage ?? "passes");
  const [saving, setSaving] = useState(false);

  if (!annotationProject.has_stages) return null;

  const onChange = async (next: Stage) => {
    const previous = value;
    setValue(next);
    setSaving(true);
    try {
      await api.annotationProjects.update(annotationProject.id, { default_stage: next });
      client.invalidateQueries({ queryKey: ["annotation_project"] });
      client.invalidateQueries({ queryKey: ["annotation_project_species_counts"] });
      toast.success("Default labels updated");
    } catch (error) {
      setValue(previous);
      toast.error(apiErrorMessage(error, "Failed to update the default labels"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <H3 className="!mb-0">Default labels</H3>
          <p className="text-sm text-stone-500">
            The labels everyone sees until they pick another stage. Every box exists once; only its
            label changes.
          </p>
        </div>
        <select
          className={SELECT_CLASS}
          aria-label="Default labels of the project"
          value={value}
          disabled={saving}
          onChange={(event) => onChange(event.target.value as Stage)}
        >
          {STAGES.map((stage) => (
            <option key={stage} value={stage}>
              {STAGE_LABELS[stage]}
            </option>
          ))}
        </select>
      </div>
    </Card>
  );
}
