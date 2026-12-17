import { useCallback, useMemo } from "react";

import drawGeometry from "@/draw/geometry";
import { BLUE, GREEN, ORANGE } from "@/draw/styles";
import { scaleGeometryToWindow, scaleTimeToWindow } from "@/utils/geometry";
import {
  getPassColor,
  getPassColors,
  getPassContext,
  getPassTimeRange,
} from "@/utils/passes";

import type { SoundEventAnnotation, SpectrogramWindow } from "@/types";

const EMPTY_IDS = new Set<number>();

const IDLE_STYLE = {
  borderColor: BLUE,
  fillColor: BLUE,
  borderWidth: 2,
  fillAlpha: 0.1,
};

const SELECTED_STYLE = {
  borderColor: GREEN,
  fillColor: GREEN,
  borderWidth: 2,
  fillAlpha: 0.2,
};

const PASS_SIBLING_STYLE = {
  borderColor: ORANGE,
  fillColor: ORANGE,
  borderWidth: 2,
  fillAlpha: 0.15,
};

function getAnnotationStyle(
  annotation: SoundEventAnnotation,
  selectedSoundEventAnnotation: SoundEventAnnotation | null | undefined,
  passSiblingIds: Set<number>,
  multiSelectedIds: Set<number>,
  passColors: Map<number, string>,
) {
  if (
    (selectedSoundEventAnnotation &&
      selectedSoundEventAnnotation.id === annotation.id) ||
    multiSelectedIds.has(annotation.id)
  ) {
    return SELECTED_STYLE;
  }

  // Bat passes stage: every box in the color of its pass (sonari#164); the selected
  // call's pass stands out.
  const passColor = passColors.get(annotation.id);
  if (passColor != null) {
    const inSelectedPass = passSiblingIds.has(annotation.id);
    return {
      borderColor: passColor,
      fillColor: passColor,
      borderWidth: inSelectedPass ? 3 : 2,
      fillAlpha: inSelectedPass ? 0.25 : 0.1,
    };
  }

  if (passSiblingIds.has(annotation.id)) {
    return PASS_SIBLING_STYLE;
  }

  return IDLE_STYLE;
}

export default function useAnnotationDraw({
  window,
  annotations,
  selectedSoundEventAnnotation,
  passSiblingIds = EMPTY_IDS,
  multiSelectedIds = EMPTY_IDS,
}: {
  window: SpectrogramWindow;
  annotations: SoundEventAnnotation[];
  selectedSoundEventAnnotation?: SoundEventAnnotation | null;
  passSiblingIds?: Set<number>;
  /** Further selected sound events (Shift + click), drawn like the selected one. */
  multiSelectedIds?: Set<number>;
}) {
  const passBracket = selectedSoundEventAnnotation
    ? getPassContext(selectedSoundEventAnnotation, annotations)
    : null;
  const passColors = useMemo(() => getPassColors(annotations), [annotations]);

  const draw = useCallback(
    (ctx: CanvasRenderingContext2D) => {
      if (passBracket) {
        const range = getPassTimeRange(passBracket.events);
        if (range) {
          const startX = scaleTimeToWindow(range.start, window);
          const endX = scaleTimeToWindow(range.end, window);
          const y = 4;

          ctx.save();
          ctx.strokeStyle = getPassColor(passBracket.passIndex);
          ctx.lineWidth = 1;
          ctx.globalAlpha = 0.6;
          ctx.beginPath();
          ctx.moveTo(startX, y);
          ctx.lineTo(endX, y);
          ctx.stroke();
          ctx.restore();
        }
      }

      const drawOrder = [...annotations].sort((a, b) => {
        const rank = (annotation: SoundEventAnnotation) => {
          if (
            selectedSoundEventAnnotation?.id === annotation.id ||
            multiSelectedIds.has(annotation.id)
          ) {
            return 2;
          }
          if (passSiblingIds.has(annotation.id)) {
            return 1;
          }
          return 0;
        };
        return rank(a) - rank(b);
      });

      for (const item of drawOrder) {
        const geometry = scaleGeometryToWindow(
          // @ts-ignore
          item.geometry,
          window,
        );
        drawGeometry(
          ctx,
          geometry,
          getAnnotationStyle(
            item,
            selectedSoundEventAnnotation,
            passSiblingIds,
            multiSelectedIds,
            passColors,
          ),
        );
      }
    },
    [
      window,
      annotations,
      selectedSoundEventAnnotation,
      passSiblingIds,
      multiSelectedIds,
      passBracket,
      passColors,
    ],
  );

  return draw;
}
