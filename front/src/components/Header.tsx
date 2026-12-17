import type { ReactNode } from "react";

import Breadcrumbs, { type Crumb } from "@/components/navigation/Breadcrumbs";

/**
 * The top of every page, as in ecohub: breadcrumbs with the page's actions on the right
 * (mint rule below), then the page header (title, tabs). No band: it sits on the page
 * background. `children` may be left out where the breadcrumbs already name the page
 * (the annotate view keeps its height for the spectrogram).
 */
export default function Header({
  crumbs,
  actions,
  children,
}: {
  crumbs: Crumb[];
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="px-4 pt-3 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-base-300 pb-2">
        <Breadcrumbs crumbs={crumbs} />
        {actions != null && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children != null && <div className="pt-4 pb-1">{children}</div>}
    </header>
  );
}
