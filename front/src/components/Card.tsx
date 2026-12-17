import classNames from "classnames";

import type { HTMLAttributes } from "react";

export default function Card({
  children,
  className,
  ...rest
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={classNames(
        "border flex flex-col gap-3 p-4 rounded-md border-ink-200 dark:border-ink-800 text-ink-700 dark:text-ink-300",
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}
