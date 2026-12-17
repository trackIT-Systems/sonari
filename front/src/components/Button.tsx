import classnames from "classnames";
import { ForwardedRef, forwardRef, memo } from "react";

import type { Mode, Variant } from "@/components/common";
import type { ButtonHTMLAttributes, ReactNode } from "react";

// ecohub's focus: a 2px ring in the focus color with a 2px gap (white on dark-green areas, mint
// in the dark theme). focus-visible: a mouse click must not leave a ring that reads as "on".
const FOCUS_STYLE =
  "focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring";

// Disabled controls: mint fill and slate-green label, no hover (brand DESIGN.md, Buttons).
const DISABLED_FILLED =
  "disabled:cursor-not-allowed disabled:border-ink-300 disabled:bg-ink-200 disabled:text-ink-500 dark:disabled:border-ink-600 dark:disabled:bg-ink-700 dark:disabled:text-ink-400";

/*
 * Buttons as in ecohub (PRODUCT.md, UI Rules, Color): signal-orange (`cta`) only for the one
 * primary action in view, dark-green for ordinary actions, neutral outline for the rest,
 * red for destructive ones. Hover moves the fill away from its label color.
 */
const CLASS_NAMES = {
  filled: {
    cta: "border-primary bg-primary text-primary-content hover:bg-[color-mix(in_srgb,var(--color-primary)_85%,white)]",
    primary:
      "border-secondary bg-secondary text-secondary-content hover:border-brand-700 hover:bg-brand-700 dark:hover:border-brand-500 dark:hover:bg-brand-500",
    secondary:
      "border-control bg-base-100 text-base-content hover:bg-ink-200 dark:hover:bg-ink-700",
    danger: "border-danger bg-danger text-white hover:border-danger-hover hover:bg-danger-hover",
    success:
      "border-secondary bg-secondary text-secondary-content hover:border-brand-700 hover:bg-brand-700 dark:hover:border-brand-500 dark:hover:bg-brand-500",
    warning: "border-warning bg-warning-tint text-warning hover:bg-[color-mix(in_srgb,var(--color-warning)_12%,var(--color-base-100))]",
    info: "border-ink-500 bg-ink-500 text-white hover:border-ink-600 hover:bg-ink-600",
    common: `border ${DISABLED_FILLED}`,
  },
  outline: {
    cta: "border-primary text-base-content hover:bg-primary/15",
    primary: "border-secondary text-heading hover:bg-brand-100 dark:border-brand-400 dark:hover:bg-ink-700",
    secondary: "border-control text-base-content hover:bg-ink-200 dark:hover:bg-ink-700",
    danger: "border-error text-error hover:bg-error-tint",
    success: "border-success text-success hover:bg-success-tint",
    warning: "border-warning text-warning hover:bg-warning-tint",
    info: "border-info text-info hover:bg-info-tint",
    common: `border bg-transparent ${DISABLED_FILLED}`,
  },
  text: {
    cta: "text-link",
    primary: "text-link",
    secondary: "text-ink-600 hover:text-base-content dark:text-ink-300",
    danger: "text-error",
    success: "text-success",
    warning: "text-warning",
    info: "text-info",
    common:
      "bg-transparent underline-offset-2 hover:underline disabled:cursor-not-allowed disabled:text-ink-400 disabled:no-underline",
  },
};

export function getButtonClassName({
  variant = "primary",
  mode = "filled",
  padding = "p-2.5",
}: {
  variant?: Variant;
  mode?: Mode;
  padding?: string;
}) {
  return classnames(
    CLASS_NAMES[mode][variant],
    CLASS_NAMES[mode]["common"],
    FOCUS_STYLE,
    padding,
    "group flex flex-row items-center rounded text-center text-sm font-medium",
  );
}

const Button = memo(forwardRef(function Button(
  {
    children,
    variant = "primary",
    mode = "filled",
    padding = "p-2.5",
    className,
    pressed,
    ...props
  }: {
    children: ReactNode;
    /** For toggle buttons: marks the on state with a ring and aria-pressed. */
    pressed?: boolean;
    variant?: Variant;
    padding?: string;
    mode?: Mode;
  } & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "ref">,
  ref: ForwardedRef<HTMLButtonElement>,
) {
  const baseClass = getButtonClassName({ variant, mode, padding });
  return (
    <button
      className={classnames(
        baseClass,
        pressed && "ring-2 ring-secondary ring-offset-1 ring-offset-base-100 dark:ring-brand-400",
        className,
      )}
      aria-pressed={pressed}
      {...props}
      ref={ref}
    >
      {children}
    </button>
  );
}));

export default Button;
