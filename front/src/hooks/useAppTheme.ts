"use client";

import { useCallback, useEffect, useState } from "react";

import {
  THEME_STORAGE_KEY,
  applyTheme,
  readStoredTheme,
  type AppTheme,
} from "@/utils/theme";

/** The current theme and a toggle; follows changes made in other tabs (Sonari or EcoHub). */
export default function useAppTheme() {
  const [theme, setTheme] = useState<AppTheme>("light");

  useEffect(() => {
    setTheme(readStoredTheme());
    const onStorage = (event: StorageEvent) => {
      if (event.key !== THEME_STORAGE_KEY) return;
      const next = readStoredTheme();
      document.documentElement.setAttribute("data-theme", next);
      setTheme(next);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((current) => {
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      return next;
    });
  }, []);

  return { theme, toggleTheme };
}
