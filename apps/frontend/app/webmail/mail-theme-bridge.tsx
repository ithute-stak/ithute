"use client";

import { useLayoutEffect } from "react";
import { useMailPreferences, useResolvedTheme } from "./mail-preferences";

export function MailThemeBridge() {
  const { preferences, ready } = useMailPreferences();
  const resolved = useResolvedTheme(preferences.theme);

  useLayoutEffect(() => {
    if (!ready) return;
    const root = document.documentElement;
    const wasDark = root.classList.contains("dark");
    const scheme = root.style.colorScheme;
    root.dataset.imailTheme = resolved;
    root.dataset.imailThemePreference = preferences.theme;
    root.classList.toggle("dark", resolved === "dark");
    root.style.colorScheme = resolved === "dark" ? "dark" : "light";
    return () => {
      delete root.dataset.imailTheme;
      delete root.dataset.imailThemePreference;
      root.classList.toggle("dark", wasDark);
      root.style.colorScheme = scheme;
    };
  }, [preferences.theme, ready, resolved]);

  return null;
}
