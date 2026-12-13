/** Theme persistence + chart ink helpers (Sprint 9). */

export type Theme = "dark" | "light";
const KEY = "beastmatch.theme.v1";

export function getTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    /* private mode */
  }
}

export function initTheme(): void {
  document.documentElement.dataset.theme = getTheme();
}

export function chartInk(): string {
  return document.documentElement?.dataset.theme === "light" ? "#1c2433" : "#e8eaf0";
}
export function chartMuted(): string {
  return document.documentElement?.dataset.theme === "light" ? "#5a6577" : "#9aa3b2";
}
export function chartGrid(): string {
  return document.documentElement?.dataset.theme === "light" ? "#d5dae3" : "#333948";
}
