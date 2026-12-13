/** Persisted run defaults (Sprint 9 settings). */

export interface RunDefaults {
  defaultRuns: number;
  defaultSeed: number;
  defaultPreset: string;
  defaultTargeting: string;
}

const KEY = "beastmatch.runDefaults.v1";
const FALLBACK: RunDefaults = { defaultRuns: 200, defaultSeed: 42, defaultPreset: "meme_canon", defaultTargeting: "nearest" };

export function getRunDefaults(): RunDefaults {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { ...FALLBACK };
    return { ...FALLBACK, ...(JSON.parse(raw) as Partial<RunDefaults>) };
  } catch {
    return { ...FALLBACK };
  }
}

export function saveRunDefaults(defaults: RunDefaults): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(defaults));
  } catch {
    /* private mode */
  }
}
