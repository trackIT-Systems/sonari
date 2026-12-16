"use client";
import classNames from "classnames";

import { STAGES, STAGE_LABELS } from "@/utils/stage";

import { useStage } from "./StageContext";

/** Detector · Species list · Bat passes; hidden for projects with detector labels only. */
export default function StageSwitch({ className }: { className?: string }) {
  const { stage, enabled, setStage } = useStage();
  if (!enabled) return null;
  return (
    <div
      role="radiogroup"
      aria-label="Labels of stage"
      className={classNames("flex flex-row flex-wrap items-center gap-1", className)}
    >
      <span className="text-xs font-medium text-stone-500 dark:text-stone-400">Labels:</span>
      {STAGES.map((value) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={stage === value}
          className={classNames(
            "rounded-md border px-2 py-0.5 text-xs font-medium transition-colors",
            stage === value
              ? "border-emerald-500 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-stone-300 bg-stone-100 text-stone-500 hover:text-stone-700 dark:border-stone-600 dark:bg-stone-800 dark:text-stone-400 dark:hover:text-stone-200",
          )}
          onClick={() => stage !== value && setStage(value)}
        >
          {STAGE_LABELS[value]}
        </button>
      ))}
    </div>
  );
}
