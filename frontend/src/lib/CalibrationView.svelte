<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { getCalibration, getLatestCalibration, pct, startCalibration } from "./api";
  import type { CalibrationRun } from "./types";

  let run: CalibrationRun | null = null;
  let error = "";
  let busy = false;
  let pollTimer: ReturnType<typeof setInterval> | undefined;

  function stopPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = undefined;
  }

  function startPolling(id: number) {
    stopPolling();
    pollTimer = setInterval(async () => {
      try {
        run = await getCalibration(id);
        if (run.status === "done" || run.status === "error" || run.status === "cancelled") {
          stopPolling();
          busy = false;
        }
      } catch {
        /* keep polling */
      }
    }, 2000);
  }

  async function launch(quick: boolean, fit: boolean) {
    error = "";
    busy = true;
    try {
      run = await startCalibration(quick, fit);
      startPolling(run.id);
    } catch (e) {
      error = String(e);
      busy = false;
    }
  }

  onMount(async () => {
    try {
      run = await getLatestCalibration();
      if (run.status === "queued" || run.status === "running") {
        busy = true;
        startPolling(run.id);
      }
    } catch {
      run = null; // no calibration runs yet
    }
  });
  onDestroy(stopPolling);

  $: results = run?.results ?? null;
  $: running = busy || run?.status === "queued" || run?.status === "running";
</script>

<div class="card">
  <h2>Calibration — Tier A vs Tier B parity</h2>
  <p class="muted">
    The suite runs ~15 scenarios through both engines and compares defender win rates (acceptance: Tier A within
    ±5pp of Tier B). Full runs take several minutes; quick runs skip the three full-meme cases. Residual divergences
    are documented in <code>docs/calibration.md</code>.
  </p>
  <div style="display:flex;gap:0.6rem">
    <button class="primary" disabled={running} on:click={() => launch(true, false)}>Run quick suite</button>
    <button disabled={running} on:click={() => launch(false, false)}>Run full suite</button>
    <button disabled={running} on:click={() => launch(true, true)}>Quick + fit search</button>
  </div>
  {#if error}<p class="error">{error}</p>{/if}
  {#if run}
    <p class="muted" style="margin-top:0.8rem">
      run #{run.id} · status {run.status} · engine {run.engine_version} · params {JSON.stringify(run.params)}
      {#if running && run.total}· progress {run.done ?? 0}/{run.total}{/if}
    </p>
    {#if run.error}<p class="error">{run.error}</p>{/if}
  {/if}
</div>

{#if !run}
  <div class="card"><p class="muted">No calibration runs yet. Run the quick suite above to compare Tier A against Tier B.</p></div>
{/if}

{#if results}
  <div class="card">
    <div class="stat-grid">
      <div><div class="label">Cases</div><div class="big-stat">{results.summary.cases}</div></div>
      <div><div class="label">PASS (±5pp)</div><div class="big-stat">{results.summary.pass_count}</div></div>
      <div><div class="label">Mean |Δ|</div><div class="big-stat">{results.summary.mean_abs_delta_pp.toFixed(1)}pp</div></div>
      <div><div class="label">Max |Δ|</div><div class="big-stat">{results.summary.max_abs_delta_pp.toFixed(1)}pp</div></div>
    </div>
  </div>

  <div class="card">
    <table>
      <thead>
        <tr><th>Case</th><th>Tier A win</th><th>Tier B win</th><th>Δ (A−B)</th><th>Verdict</th><th>Duration A→B</th><th>Survivors A/B</th></tr>
      </thead>
      <tbody>
        {#each results.rows as row}
          <tr class="static-row">
            <td>{row.case}</td>
            <td>{pct(row.win_rate_a)}</td>
            <td>{pct(row.win_rate_b)}</td>
            <td>{row.delta_pp > 0 ? "+" : ""}{row.delta_pp.toFixed(1)}pp</td>
            <td>
              <span class:pass={row.verdict === "PASS"} class:drift={row.verdict !== "PASS"}>
                {row.verdict === "PASS" ? "✓ PASS" : "⚠ DRIFT"}
              </span>
            </td>
            <td class="muted">{row.duration_a_s.toFixed(0)}s → {row.duration_b_s.toFixed(0)}s</td>
            <td class="muted">{(100 * row.survivor_frac_a).toFixed(0)}% / {(100 * row.survivor_frac_b).toFixed(0)}%</td>
          </tr>
          {#if row.notes}<tr class="static-row"><td colspan="7" class="muted" style="padding-top:0">{row.notes}</td></tr>{/if}
        {/each}
      </tbody>
    </table>
  </div>

  {#if results.fit}
    <div class="card">
      <h2>Tier A fit search (scored vs Tier B)</h2>
      <table>
        <thead><tr><th>Params</th><th>Mean |Δ|</th><th>Max |Δ|</th></tr></thead>
        <tbody>
          {#each results.fit.candidates as cand}
            <tr class="static-row">
              <td><code>{JSON.stringify(cand.params)}</code></td>
              <td>{cand.mean_abs_delta_pp.toFixed(1)}pp</td>
              <td>{cand.max_abs_delta_pp.toFixed(1)}pp</td>
            </tr>
          {/each}
        </tbody>
      </table>
      <p class="muted">Best: <code>{JSON.stringify(results.fit.best_params)}</code> (adopted only if materially better — see docs/calibration.md).</p>
    </div>
  {/if}
{:else if run}
  <div class="card"><p class="muted">Calibration running… results will appear here.</p></div>
{/if}

<style>
  .pass { color: var(--good); font-weight: 600; }
  .drift { color: var(--bad); font-weight: 600; }
  .label { color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; }
</style>
