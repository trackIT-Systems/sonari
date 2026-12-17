export type Variant =
  /** The one primary action in view: signal-orange (ecohub's daisyUI `primary`). */
  | "cta"
  /** Ordinary actions: dark-green (ecohub's `secondary`). The default. */
  | "primary"
  | "secondary"
  | "danger"
  | "success"
  | "warning"
  | "info";

export type Mode = "filled" | "outline" | "text";
