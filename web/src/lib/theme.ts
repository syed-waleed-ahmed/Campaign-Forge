import { useSyncExternalStore } from "react";

/** Light, dark, or whatever the system says. */
export type Theme = "system" | "light" | "dark";

const KEY = "theme";
const listeners = new Set<() => void>();
/** What was chosen, if this browser may not keep anything. */
let chosen: string | null = null;

function read(): Theme {
  let theme = chosen;
  try {
    theme ??= localStorage.getItem(KEY);
  } catch {
    // A browser can forbid its storage. The app then looks like the system.
  }
  return theme === "light" || theme === "dark" ? theme : "system";
}

/** Puts the theme on the page: `styles.css` has the rest. */
export function applyTheme(): void {
  const theme = read();
  if (theme === "system") delete document.documentElement.dataset["theme"];
  else document.documentElement.dataset["theme"] = theme;
}

function choose(theme: Theme): void {
  chosen = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // It stays until the page is loaded again.
  }
  applyTheme();
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  return [useSyncExternalStore(subscribe, read), choose];
}
