import type {
  Batch,
  CalibrationRun,
  JobSnapshot,
  Profile,
  Replay,
  RunRow,
  ScenarioPayload,
  SolverPayload,
  ServerSettings,
  SpeciesDef,
  SweepPayload,
} from "./types";

async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${res.status} ${path}: ${await res.text()}`);
  return (await res.json()) as T;
}

async function sendJSON<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${res.status} ${path}: ${await res.text()}`);
  return (await res.json()) as T;
}

export const getServerSettings = () => getJSON<ServerSettings>("/api/settings");

export const listSpecies = (profileId?: number) =>
  getJSON<SpeciesDef[]>(`/api/species${profileId ? `?profile_id=${profileId}` : ""}`);

export const listProfiles = () => getJSON<Profile[]>("/api/profiles");
export const createProfile = (name: string, parentId?: number) =>
  sendJSON<Profile>("POST", "/api/profiles", { name, parent_id: parentId ?? null });
export const cloneProfile = (id: number, name: string) =>
  sendJSON<Profile>("POST", `/api/profiles/${id}/clone`, { name });
export const resetProfile = (id: number) => sendJSON<Profile>("POST", `/api/profiles/${id}/reset`);
export const exportProfile = (id: number) => getJSON<any>(`/api/profiles/${id}/export`);
export const importProfile = (payload: any) => sendJSON<Profile>("POST", "/api/profiles/import", payload);
export const editStat = (
  profileId: number,
  slug: string,
  statKey: string,
  body: { value: number; source?: string | null; confidence?: string; note?: string; unit?: string },
) => sendJSON<any>("PUT", `/api/profiles/${profileId}/stats/${slug}/${statKey}`, body);

export const memeCounts = () => getJSON<{ counts: Record<string, number>; species: string[] }>("/api/meme/counts");

export const createScenario = (name: string, config: any) =>
  sendJSON<ScenarioPayload>("POST", "/api/scenarios", { name, config });
export const getScenario = (id: number) => getJSON<ScenarioPayload>(`/api/scenarios/${id}`);

export interface BatchCreateBody {
  scenario_id?: number;
  config?: any;
  profile_id?: number | null;
  n_runs: number;
  seed: number;
  workers?: number;
}
export const createBatch = (body: BatchCreateBody) => sendJSON<Batch>("POST", "/api/batches", body);
export const getBatch = (id: number) => getJSON<Batch>(`/api/batches/${id}`);
export const listBatches = () => getJSON<Batch[]>("/api/batches");
export const listRuns = (id: number, limit = 5000) =>
  getJSON<RunRow[]>(`/api/batches/${id}/runs?limit=${limit}`);
export const cancelBatch = (id: number) => sendJSON<any>("POST", `/api/batches/${id}/cancel`);
export const deleteBatch = (id: number) => sendJSON<any>("DELETE", `/api/batches/${id}`);
export const batchExportURL = (id: number, format: "json" | "csv") => `/api/batches/${id}/export?format=${format}`;

export const startCalibration = (quick: boolean, fit: boolean) =>
  sendJSON<CalibrationRun>("POST", "/api/calibration/run", { quick, fit });
export const getCalibration = (id: number) => getJSON<CalibrationRun>(`/api/calibration/${id}`);
export const getLatestCalibration = () => getJSON<CalibrationRun>("/api/calibration/latest");

export interface SweepCreateBody {
  kind: "aggression" | "count" | "tornado";
  config: any;
  profile_id?: number | null;
  species?: string;
  values?: number[];
  counts?: number[];
  side_name?: string;
  n_runs: number;
  seed: number;
}
export const startSweep = (body: SweepCreateBody) => sendJSON<SweepPayload>("POST", "/api/sweeps", body);
export const getSweep = (id: number) => getJSON<SweepPayload>(`/api/sweeps/${id}`);
export const listSweeps = () => getJSON<SweepPayload[]>("/api/sweeps");

export const createReplay = (body: { scenario_id?: number; config?: any; profile_id?: number | null; seed?: number }) =>
  sendJSON<Replay>("POST", "/api/replays", body);
export const getReplay = (id: number) => getJSON<Replay>(`/api/replays/${id}`);

export const createSolver = (body: {
  profile_id?: number | null;
  n_runs: number;
  seed: number;
  preset: string;
  targeting: string;
  aggression_overrides?: Record<string, number>;
  attackers_allied?: boolean;
}) => sendJSON<{ id: number; status: string }>("POST", "/api/solver/meme", body);
export const getSolver = (id: number) => getJSON<SolverPayload>(`/api/solver/${id}`);
export const cancelSolver = (id: number) => sendJSON<any>("POST", `/api/solver/${id}/cancel`);

/** Subscribe to SSE job events. Returns an unsubscribe function. */
export function subscribeJob(
  kind: "batches" | "solver",
  id: number,
  onProgress: (snap: JobSnapshot) => void,
  onFinal: (snap: JobSnapshot) => void,
): () => void {
  const es = new EventSource(`/api/${kind}/${id}/events`);
  const handle = (event: MessageEvent) => {
    try {
      onProgress(JSON.parse(event.data) as JobSnapshot);
    } catch {
      /* ignore malformed frames */
    }
  };
  const final = (event: MessageEvent) => {
    try {
      onFinal(JSON.parse(event.data) as JobSnapshot);
    } catch {
      /* ignore */
    } finally {
      es.close();
    }
  };
  es.addEventListener("progress", handle as EventListener);
  es.addEventListener("done", final as EventListener);
  es.addEventListener("cancelled", final as EventListener);
  es.addEventListener("error", final as EventListener);
  es.onerror = () => {
    /* EventSource auto-reconnects; final states also arrive via polling fallback in views */
  };
  return () => es.close();
}

export const pct = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `${(100 * x).toFixed(1)}%`);
