import NextLink from "next/link";

import { ChevronRightIcon, HomeIcon } from "@/components/icons";

export type Crumb = {
  label: string;
  /** Omit for the current page: it is shown as text, not as a link. */
  href?: string;
};

/**
 * Breadcrumbs as in ecohub (BreadcrumbToolbar): the home icon leads to all annotation
 * projects, then one crumb per level. Earlier crumbs are links (dark-green, underlined on
 * hover and focus); the last one is the current page, plain text at medium weight.
 */
export default function Breadcrumbs({ crumbs }: { crumbs: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumbs" className="min-w-0 text-sm">
      <ol className="flex flex-wrap items-center gap-1.5">
        <li className="flex shrink-0 items-center">
          <NextLink
            href="/annotation_projects"
            title="All annotation projects"
            aria-label="All annotation projects"
            className="inline-flex h-8 w-8 items-center justify-center rounded text-link hover:bg-ink-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring dark:hover:bg-ink-700"
          >
            <HomeIcon className="h-4 w-4" aria-hidden="true" />
          </NextLink>
        </li>
        {crumbs.map((crumb, index) => {
          const isLast = index === crumbs.length - 1;
          return (
            <li key={`${crumb.label}-${index}`} className="flex min-w-0 items-center gap-1.5">
              <ChevronRightIcon className="h-4 w-4 shrink-0 text-control" aria-hidden="true" />
              {crumb.href && !isLast ? (
                <NextLink
                  href={crumb.href}
                  className="truncate font-medium text-link underline-offset-2 hover:underline focus-visible:underline"
                >
                  {crumb.label}
                </NextLink>
              ) : (
                <span className="truncate font-medium" aria-current={isLast ? "page" : undefined}>
                  {crumb.label}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
