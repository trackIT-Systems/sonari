export type AppTheme = "light" | "dark";

/**
 * EcoHub's own key: both apps run on the same site, so a theme chosen in one is the theme of
 * the other (ecohub frontend/src/shared/composables/useAppTheme.ts).
 */
export const THEME_STORAGE_KEY = "ecohub-theme";

/**
 * Sets the theme before the first paint, so a dark page does not flash light. Inlined in the
 * root layout's <head>; keep it in step with readStoredTheme.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem("${THEME_STORAGE_KEY}");document.documentElement.setAttribute("data-theme",t==="dark"?"dark":"light")}catch(e){document.documentElement.setAttribute("data-theme","light")}})();`;

/** Light unless dark was chosen, as in EcoHub: the system setting does not count. */
export function readStoredTheme(): AppTheme {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function applyTheme(theme: AppTheme) {
  document.documentElement.setAttribute("data-theme", theme);
  try {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    /* storage unavailable: the theme lasts for this page only */
  }
}
