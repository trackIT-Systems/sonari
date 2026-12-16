import { isAxiosError } from "axios";
import toast from "react-hot-toast";

import Button from "@/components/Button";

import type { SoundEventAnnotation } from "@/types";

/** Users that write model labels; their events have nothing to hand back. */
const MODEL_USERNAMES = new Set(["yolobat", "birdedge", "anuravox"]);

/**
 * Whether a reset could change the event: a human owns it or added a label. A rejection
 * (× on a model label) makes the user the owner, so it counts too.
 */
export function canResetToModel(annotation: SoundEventAnnotation): boolean {
  const owner = annotation.created_by?.username;
  if (owner != null && !MODEL_USERNAMES.has(owner)) return true;
  return (annotation.tag_sources ?? []).some((source) => source.source_class === "human");
}

/** "Reset to model label" for the selected sound event (sonari#154). */
export default function ResetToModelButton({
  soundEventAnnotation,
  onReset,
}: {
  soundEventAnnotation: SoundEventAnnotation;
  onReset: () => Promise<unknown>;
}) {
  if (!canResetToModel(soundEventAnnotation)) return null;
  return (
    <Button
      mode="text"
      variant="secondary"
      padding="px-2 py-1"
      title="Remove your species, type and pass labels and show the model's again. A moved box goes back to where the model drew it."
      onClick={async () => {
        try {
          await onReset();
          toast.success("Reset to model label");
        } catch (error) {
          toast.error(
            isAxiosError(error) && error.response?.status === 409
              ? "This sound event has no model label to go back to."
              : "Could not reset the sound event",
          );
        }
      }}
    >
      Reset to model label
    </Button>
  );
}
