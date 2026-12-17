import Button from "@/components/Button";
import { H4 } from "@/components/Headings";
import { PreviousIcon, NextIcon } from "@/components/icons";
import {
  formatPassLabel,
  formatPassState,
  getPassColor,
  getPassContext,
  getPassState,
  isNoPass,
} from "@/utils/passes";

import type { SoundEventAnnotation } from "@/types";

export default function PassContext({
  soundEventAnnotation,
  allSoundEventAnnotations,
  onSelectSoundEventAnnotation,
}: {
  soundEventAnnotation: SoundEventAnnotation;
  allSoundEventAnnotations: SoundEventAnnotation[];
  onSelectSoundEventAnnotation?: (annotation: SoundEventAnnotation) => void;
}) {
  const passContext = getPassContext(
    soundEventAnnotation,
    allSoundEventAnnotations,
  );

  const passState = getPassState(soundEventAnnotation.tags);

  if (passContext == null) {
    if (!isNoPass(soundEventAnnotation)) {
      return null;
    }
    return (
      <div className="flex min-w-0 flex-col gap-1 rounded-md border border-dashed border-stone-300 p-3 text-center dark:border-stone-600">
        <H4 className="leading-tight">No pass</H4>
        <div className="text-sm text-stone-600 dark:text-stone-300">
          {passState != null && passState !== "tracked"
            ? `${formatPassState(passState)}, not part of a pass`
            : "This call belongs to no pass."}
        </div>
      </div>
    );
  }

  const { passTag, events, index, total, passes, passIndex } = passContext;
  const previousEvent = index > 0 ? events[index - 1] : null;
  const nextEvent = index < total - 1 ? events[index + 1] : null;
  const previousPass = passIndex > 0 ? passes[passIndex - 1] : null;
  const nextPass = passIndex < passes.length - 1 ? passes[passIndex + 1] : null;
  const shownState =
    passState != null && passState !== "tracked" ? formatPassState(passState) : null;

  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-md border border-stone-200 p-3 dark:border-stone-600">
      <H4 className="flex items-center justify-center gap-2 leading-tight">
        <PassSwatch passIndex={passIndex} />
        Pass {formatPassLabel(passTag)}
      </H4>
      {shownState != null && (
        <div className="text-center text-sm font-medium text-stone-700 dark:text-stone-200">
          {shownState}
        </div>
      )}
      <div className="text-center text-sm text-stone-600 dark:text-stone-300">
        Call {index + 1} of {total}
      </div>
      <div className="flex justify-center gap-2">
        <Button
          mode="text"
          variant="info"
          disabled={previousEvent == null}
          onClick={() => previousEvent && onSelectSoundEventAnnotation?.(previousEvent)}
        >
          <PreviousIcon className="inline-block h-4 w-4" />
          Previous in pass
        </Button>
        <Button
          mode="text"
          variant="info"
          disabled={nextEvent == null}
          onClick={() => nextEvent && onSelectSoundEventAnnotation?.(nextEvent)}
        >
          Next in pass
          <NextIcon className="inline-block h-4 w-4" />
        </Button>
      </div>
      <div className="flex justify-center gap-2 border-t border-stone-200 pt-2 dark:border-stone-600">
        <Button
          mode="text"
          variant="secondary"
          disabled={previousPass == null}
          onClick={() => previousPass && onSelectSoundEventAnnotation?.(previousPass.events[0])}
        >
          <PreviousIcon className="inline-block h-4 w-4" />
          {previousPass != null ? (
            <>
              <PassSwatch passIndex={passIndex - 1} />
              Pass {formatPassLabel(previousPass.passTag)} · {formatCalls(previousPass.events.length)}
            </>
          ) : (
            "Previous pass"
          )}
        </Button>
        <Button
          mode="text"
          variant="secondary"
          disabled={nextPass == null}
          onClick={() => nextPass && onSelectSoundEventAnnotation?.(nextPass.events[0])}
        >
          {nextPass != null ? (
            <>
              <PassSwatch passIndex={passIndex + 1} />
              Pass {formatPassLabel(nextPass.passTag)} · {formatCalls(nextPass.events.length)}
            </>
          ) : (
            "Next pass"
          )}
          <NextIcon className="inline-block h-4 w-4" />
        </Button>
      </div>
    </div>
  );
}

function formatCalls(count: number): string {
  return count === 1 ? "1 call" : `${count} calls`;
}

/** The pass's box color, as a dot. */
function PassSwatch({ passIndex }: { passIndex: number }) {
  return (
    <span
      aria-hidden
      className="inline-block h-3 w-3 shrink-0 rounded-full"
      style={{ backgroundColor: getPassColor(passIndex) }}
    />
  );
}
