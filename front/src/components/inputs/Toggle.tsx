import classNames from "classnames";
import { useRef, RefObject } from "react";
import { type AriaToggleButtonProps, useToggleButton } from "react-aria";
import { useToggleState } from "react-stately";

export default function Toggle({
  label = "Toggle",
  buttonRef,
  ...props
}: {
  label?: string;
  buttonRef?: RefObject<HTMLButtonElement>;
} & AriaToggleButtonProps) {

  const defaultRef = useRef(null);
  const ref = buttonRef || defaultRef;

  let state = useToggleState(props);
  let { buttonProps } = useToggleButton(props, state, ref);

  return (
    <button
      {...buttonProps}
      className={classNames(
        "relative inline-flex items-center h-5 w-12 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring",
        {
          // On: dark-green (mint in the dark theme, where dark-green fails as a graphic).
          "bg-secondary dark:bg-brand-400": state.isSelected,
          // Off: an empty track in the control color, so it never reads as on.
          "!border-control bg-ink-200 dark:bg-ink-700": !state.isSelected,
        },
      )}
      ref={ref}
    >
      <span className="sr-only">{label}</span>
      <span
        aria-hidden="true"
        className={classNames(
          "pointer-events-none inline-block h-4 w-4 transform rounded-full shadow ring-0 transition duration-200 ease-in-out",
          {
            "translate-x-7 bg-white dark:bg-ink-900": state.isSelected,
            "translate-x-0 bg-ink-500": !state.isSelected,
          },
        )}
      />
    </button>
  );
}
