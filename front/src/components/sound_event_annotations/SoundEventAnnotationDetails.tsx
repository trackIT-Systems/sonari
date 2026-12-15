import { DescriptionData, DescriptionTerm } from "@/components/Description";
import { H4 } from "@/components/Headings";
import { useTagLabel } from "@/components/tags/SpeciesDisplayContext";

import type { SoundEventAnnotation } from "@/types";

type ConfidenceRow = { key: string; label: string | null; value: number };

/** Confidence features of events written before sonari#150 (birdedge: species, else detection). */
function getConfidenceFeatures(
  features: SoundEventAnnotation["features"],
  creatorUsername: string | undefined,
) {
  const allFeatures = features ?? [];
  const speciesFeatures = allFeatures.filter((f) =>
    f.name.startsWith("species_confidence"),
  );
  const detectionFeatures = allFeatures.filter((f) =>
    f.name.startsWith("detection_confidence"),
  );

  if (creatorUsername === "birdedge" && speciesFeatures.length > 0) {
    return speciesFeatures;
  }
  if (detectionFeatures.length > 0) {
    return detectionFeatures;
  }
  return speciesFeatures;
}

/**
 * The confidence of each shown tag whose link carries one. Events written before
 * sonari#150 carry it in their features instead.
 */
export function confidenceRows(
  soundEventAnnotation: SoundEventAnnotation,
  tagLabel: (tag: { key: string; value: string }) => string,
): ConfidenceRow[] {
  const linked = soundEventAnnotation.tag_confidences ?? [];
  if (linked.length > 0) {
    return linked.map((tag) => ({
      key: `${tag.key}:${tag.value}`,
      label: tagLabel(tag),
      value: tag.confidence,
    }));
  }
  return getConfidenceFeatures(
    soundEventAnnotation.features,
    soundEventAnnotation.created_by?.username,
  ).map((feature) => ({ key: feature.name, label: null, value: feature.value }));
}

export default function SoundEventAnnotationDetails({
  soundEventAnnotation,
}: {
  soundEventAnnotation: SoundEventAnnotation;
}) {
  const tagLabel = useTagLabel();
  const confidences = confidenceRows(soundEventAnnotation, tagLabel);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex justify-between items-center gap-2 mb-2">
        <H4 className="text-center whitespace-nowrap">Details</H4>
      </div>
      <div className="flex flex-row flex-wrap gap-4">
        {confidences.map((row) => (
          <div key={row.key}>
            <DescriptionTerm>
              {row.label ? `Confidence (${row.label})` : "Confidence"}
            </DescriptionTerm>
            <DescriptionData>{row.value.toLocaleString()}</DescriptionData>
          </div>
        ))}
        {soundEventAnnotation.created_by && (
          <div>
            <DescriptionTerm>Created by</DescriptionTerm>
            <DescriptionData>{soundEventAnnotation.created_by.username}</DescriptionData>
          </div>
        )}
      </div>
    </div>
  );
}
