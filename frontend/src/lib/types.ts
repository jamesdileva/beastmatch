export interface StatValue {
  value: number;
  unit: string;
  source: string | null;
  confidence: "low" | "med" | "high";
  note: string;
}

export interface SpeciesDef {
  slug: string;
  name: string;
  category: string;
  icon: string;
  stats: Record<string, StatValue>;
  flags: { can_climb: boolean; can_fly: boolean };
  abilities: Array<Record<string, unknown>>;
}

export interface Profile {
  id: number;
  name: string;
  parent_id: number | null;
  is_default: boolean;
  created_at: string;
}

export interface BatchSummary {
  n_runs: number;
  outcomes: Record<string, number>;
  defender_win_rate: number;
  defender_win_ci: [number, number];
  you_survival_mean_s: number | null;
  you_survival_median_s: number | null;
  duration_mean_s: number;
  casualty_bands?: Array<{ t: number; mean_counts: Record<string, number>; total_alive: number }>;
}

export interface Batch {
  id: number;
  scenario_id: number;
  profile_id: number;
  solver_id: number | null;
  tier: string;
  n_runs: number;
  base_seed: number;
  engine_version: string;
  status: string;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  runs_count: number;
  summary: BatchSummary | null;
  scenario_name: string | null;
  scenario_format: string | null;
  job?: JobSnapshot | null;
}

export interface RunRow {
  run_idx: number;
  outcome: string;
  duration_s: number;
  you_survival_s: number | null;
  stats: Record<string, unknown>;
}

export interface JobSnapshot {
  kind: string;
  id: number;
  status: string;
  done: number;
  total: number;
  error: string | null;
}

export interface SolverRanking {
  rank?: number;
  defenders: string[];
  batch_id: number;
  win_rate: number | null;
  ci_low: number | null;
  ci_high: number | null;
  outcomes: Record<string, number> | null;
  you_survival_mean_s: number | null;
}

export interface SolverPayload {
  id: number;
  status: string;
  done: number | null;
  total: number;
  error: string | null;
  n_runs_per_pair: number;
  base_seed: number;
  params: Record<string, unknown>;
  rankings: SolverRanking[] | null;
}

export interface CalibrationRow {
  case: string;
  notes: string;
  config_hash: string;
  win_rate_a: number;
  win_rate_b: number;
  delta_pp: number;
  abs_delta_pp: number;
  verdict: string;
  duration_a_s: number;
  duration_b_s: number;
  survivor_frac_a: number;
  survivor_frac_b: number;
}

export interface CalibrationResults {
  engine_version: string;
  rows: CalibrationRow[];
  fit: {
    candidates: Array<{ params: Record<string, unknown>; mean_abs_delta_pp: number; max_abs_delta_pp: number }>;
    best_params: Record<string, unknown>;
  } | null;
  summary: { cases: number; pass_count: number; mean_abs_delta_pp: number; max_abs_delta_pp: number };
}

export interface CalibrationRun {
  id: number;
  status: string;
  done: number | null;
  total: number | null;
  error: string | null;
  engine_version: string;
  params: Record<string, unknown>;
  results: CalibrationResults | null;
  created_at: string;
  finished_at: string | null;
}

export interface SweepPayload {
  id: number;
  kind: string;
  status: string;
  done: number | null;
  total: number | null;
  error: string | null;
  engine_version: string;
  params: Record<string, unknown>;
  results: any;
  created_at: string;
  finished_at: string | null;
}

export interface ServerSettings {
  app_version: string;
  engine_version: string;
  schema_version: number;
  db_path: string;
  data_dir: string;
  log_path: string;
}

export interface Replay {
  id: number;
  scenario_id: number | null;
  profile_id: number;
  tier: string;
  seed: number;
  engine_version: string;
  engine_mismatch: boolean;
  created_at: string;
}

export interface ScenarioPayload {
  id: number;
  name: string;
  format: string;
  config_hash: string;
  created_at: string;
  config: Record<string, any>;
}
