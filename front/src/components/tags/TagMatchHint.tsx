import type { ReactNode } from "react";

/** A found tag with the name the search matched, when the tag shows another ("Amsel → Turdus merula"). */
export default function TagMatchHint({ name, children }: { name: string | null; children: ReactNode }) {
  if (name == null) return <>{children}</>;
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="text-xs text-stone-500 dark:text-stone-400">{name} →</span>
      {children}
    </span>
  );
}
