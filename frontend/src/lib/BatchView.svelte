<script lang="ts">
  import * as echarts from "echarts";
  import { onDestroy, onMount } from "svelte";
  import {
    batchExportURL,
    cancelBatch,
    createReplay,
    getBatch,
    getLatestCalibration,
    getScenario,
    listProfiles,
    listRuns,
    listSpecies,
    pct,
    subscribeJob,
  } from "./api";
  import { chartGrid, chartInk, chartMuted } from "./theme";
  import type { Batch, CalibrationRow, Profile, RunRow, ScenarioPayload, SpeciesDef } from "./types";

  export let batchId: number;
  export let onBack: (() => void) | undefined = undefined;
  export let onOpenArena: ((replayId: number) => void) | undefined = undefined;
  export let onOpenInfo: (() => void) | undefined = undefined;

  let batch: Batch | null = null;
  let runs: RunRow[] = [];
  let scenario: ScenarioPayload | null = null;
  let species: SpeciesDef[] = [];
  let profiles: Profile[] = [];
  let error = "";
  let liveDone = 0;
  let chartEl: HTMLDivElement;
  let bandsChartEl: HTMLDivElement;
  let chart: any = null;
  let bandsChart: any = null;
  let unsubscribe: (() => void) | null = null;
  let calibRow: CalibrationRow | null = null;

  $: profileName = profiles.find((p) => p.id === batch?.profile_id)?.name ?? "—";
  $: lowConfidence = (() => {
    if (!scenario) return [] as string[];
    const inScenario = new Set<string>();
    for (const side of scenario.config.sides ?? []) {
      for (const g of side.groups ?? []) inScenario.add(g.species);
    }
    if (scenario.config.sides?.[0]?.include_you) inScenario.add("human");
    const out: string[] = [];
    for (const sp of species) {
      if (!inScenario.has(sp.slug)) continue;
      for (const [key, stat] of Object.entries(sp.stats)) {
        if (stat.confidence === "low") out.push(`${sp.slug}.${key}`);
      }
    }
    return out;
  })();

  async function load() {
    try {
      batch = await getBatch(batchId);
      scenario = await getScenario(batch.scenario_id);
      try {
        const latest = await getLatestCalibration();
        calibRow = latest.results?.rows.find((r) => r.config_hash === scenario?.config_hash) ?? null;
      } catch {
        calibRow = null; // no calibration runs yet
      }
      profiles = await listProfiles();
      species = await listSpecies(batch.profile_id ?? undefined);
      if (batch.status === "done" || batch.status === "cancelled") {
        if (batch.runs_count > 0) {
          runs = await listRuns(batchId, Math.min(batch.runs_count, 10000));
          renderHistogram();
          renderBands();
        }
      } else {
        unsubscribe?.();
        unsubscribe = subscribeJob(
          "batches",
          batchId,
          (snap) => (liveDone = snap.done),
          () => void load(),
        );
      }
    } catch (e) {
      error = String(e);
    }
  }

  function renderHistogram() {
    const values = runs.map((r) => r.you_survival_s).filter((v): v is number => v !== null);
    if (!chartEl || values.length === 0) return;
    chart ??= echarts.init(chartEl);
    const max = Math.max(...values);
    const bins = 20;
    const width = max > 0 ? max / bins : 1;
    const counts = new Array(bins).fill(0);
    for (const v of values) {
      const idx = Math.min(bins - 1, Math.floor(v / width));
      counts[idx] += 1;
    }
    chart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: chartInk() },
      tooltip: {},
      grid: { left: 50, right: 16, top: 24, bottom: 44 },
      xAxis: {
        type: "category",
        name: "your survival (s)",
        data: counts.map((_, i) => `${Math.round(i * width)}`),
        axisLabel: { color: chartMuted() },
      },
      yAxis: { type: "value", name: "runs", axisLabel: { color: chartMuted() }, splitLine: { lineStyle: { color: chartGrid() } } },
      series: [{ type: "bar", data: counts, itemStyle: { color: "#e8b34b" } }],
    });
  }

  function renderBands() {
    const bands = batch?.summary?.casualty_bands;
    if (!bands?.length || !bandsChartEl) return;
    bandsChart ??= echarts.init(bandsChartEl);
    const sideOf = (label: string) =>
      label.includes(":") ? label.split(":").slice(0, -1).join(":") || label : label;
    const sides = [...new Set(Object.keys(bands[0].mean_counts).map(sideOf))];
    const colors = ["#e8b34b", "#4f9dde", "#58c472", "#e05d5d", "#b48ede"];
    bandsChart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: chartInk() },
      tooltip: { trigger: "axis" },
      legend: { textStyle: { color: chartMuted() } },
      grid: { left: 54, right: 18, top: 34, bottom: 44 },
      xAxis: { type: "category", name: "t (s)", data: bands.map((b) => b.t), axisLabel: { color: chartMuted() } },
      yAxis: { type: "value", name: "alive (mean)", axisLabel: { color: chartMuted() }, splitLine: { lineStyle: { color: chartGrid() } } },
      series: sides.map((side, i) => ({
        name: side,
        type: "line",
        smooth: true,
        symbol: "none",
        data: bands.map((b) =>
          Math.round(
            Object.entries(b.mean_counts)
              .filter(([label]) => sideOf(label) === side)
              .reduce((acc, [, v]) => acc + v, 0),
          ),
        ),
        itemStyle: { color: colors[i % colors.length] },
        lineStyle: { color: colors[i % colors.length], width: 2 },
      })),
    });
  }

  function downloadBandsPng() {
    if (!bandsChart || !batch) return;
    const a = document.createElement("a");
    a.href = bandsChart.getDataURL({
      type: "png",
      pixelRatio: 2,
      backgroundColor: document.documentElement.dataset.theme === "light" ? "#ffffff" : "#12141a",
    });
    a.download = `batch-${batch.id}-casualty-bands.png`;
    a.click();
  }

  async function doCancel() {
    await cancelBatch(batchId);
    await load();
  }

  function downloadChartPng() {
    if (!chart || !batch) return;
    const a = document.createElement("a");
    a.href = chart.getDataURL({
      type: "png",
      pixelRatio: 2,
      backgroundColor: document.documentElement.dataset.theme === "light" ? "#ffffff" : "#12141a",
    });
    a.download = `batch-${batch.id}-survival.png`;
    a.click();
  }

  function downloadResultCard() {
    if (!batch?.summary) return;
    const c = document.createElement("canvas");
    c.width = 1200;
    c.height = 630;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    const s = batch.summary;
    const batchIdNow = batch.id;
    ctx.fillStyle = "#12141a";
    ctx.fillRect(0, 0, 1200, 630);
    ctx.fillStyle = "#e8b34b";
    ctx.fillRect(0, 0, 1200, 10);
    ctx.fillStyle = "#e8eaf0";
    ctx.font = "600 44px Segoe UI, sans-serif";
    ctx.fillText("Beastmatch — who wins?", 60, 90);
    ctx.font = "400 30px Segoe UI, sans-serif";
    ctx.fillStyle = "#9aa3b2";
    ctx.fillText(batch.scenario_name ?? batch.scenario_format ?? `Batch #${batch.id}`, 60, 145);
    ctx.fillStyle = "#e8eaf0";
    ctx.font = "700 130px Segoe UI, sans-serif";
    ctx.fillText(pct(s.defender_win_rate), 60, 300);
    ctx.font = "400 34px Segoe UI, sans-serif";
    ctx.fillStyle = "#9aa3b2";
    ctx.fillText(`defenders win · 95% CI ${pct(s.defender_win_ci[0])} – ${pct(s.defender_win_ci[1])}`, 60, 355);
    // win-share bar
    const barW = 1080;
    const winFrac = Math.min(1, Math.max(0, s.defender_win_rate));
    ctx.fillStyle = "#e05d5d";
    ctx.fillRect(60, 400, barW, 36);
    ctx.fillStyle = "#58c472";
    ctx.fillRect(60, 400, barW * winFrac, 36);
    ctx.font = "400 28px Segoe UI, sans-serif";
    ctx.fillStyle = "#9aa3b2";
    ctx.fillText(
      `n=${s.n_runs} · seed ${batch.base_seed} · profile ${profileName} · engine ${batch.engine_version}`,
      60,
      490,
    );
    ctx.font = "400 24px Segoe UI, sans-serif";
    ctx.fillText("Conditional on stat profile + Tier A model — not biological truth.", 60, 560);
    c.toBlob((blob) => {
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `beastmatch-batch-${batchIdNow}-result-card.png`;
      a.click();
      URL.revokeObjectURL(url);
    }, "image/png");
  }

  let watchBusy = false;
  async function watchArena() {
    if (!batch) return;
    watchBusy = true;
    error = "";
    try {
      const replay = await createReplay({
        scenario_id: batch.scenario_id,
        profile_id: batch.profile_id,
        seed: batch.base_seed,
      });
      onOpenArena?.(replay.id);
    } catch (e) {
      error = String(e);
    } finally {
      watchBusy = false;
    }
  }

  onMount(load);
  onDestroy(() => unsubscribe?.());
</script>

{#if error}<p class="error">{error}</p>{/if}

{#if onBack}<button on:click={onBack}>← Back</button>{/if}

{#if !batch}
  <p class="muted">Loading batch #{batchId}…</p>
{:else}
  <div class="card">
    <h2>Batch #{batch.id} — {batch.scenario_name ?? batch.scenario_format}</h2>
    <p class="muted">
      status: <strong>{batch.status}</strong> · tier {batch.tier} · profile {profileName} · n={batch.n_runs} ·
      seed={batch.base_seed} · engine {batch.engine_version || "—"}
    </p>
    {#if batch.status === "queued" || batch.status === "running"}
      <progress value={liveDone || batch.runs_count} max={batch.n_runs} />
      <p class="muted">{liveDone}/{batch.n_runs} runs…</p>
      <button class="danger" on:click={doCancel}>Cancel batch</button>
    {:else if batch.error}
      <p class="error">{batch.error}</p>
    {/if}

    {#if batch.summary}
      <div class="stat-grid">
        <div>
          <div class="label">Defender win rate</div>
          <div class="big-stat">{pct(batch.summary.defender_win_rate)}</div>
          <div class="muted">95% CI {pct(batch.summary.defender_win_ci[0])} – {pct(batch.summary.defender_win_ci[1])}</div>
        </div>
        <div>
          <div class="label">Your survival (mean / median)</div>
          <div class="big-stat">
            {batch.summary.you_survival_mean_s?.toFixed(0) ?? "—"}s
            <span class="muted">/ {batch.summary.you_survival_median_s?.toFixed(0) ?? "—"}s</span>
          </div>
        </div>
        <div>
          <div class="label">Outcomes</div>
          <div>
            {#each Object.entries(batch.summary.outcomes) as [k, v]}<div>{k}: {v}</div>{/each}
          </div>
        </div>
      </div>
      {#if calibRow}
        {@const deltaPp = (batch.summary.defender_win_rate - calibRow.win_rate_b) * 100}
        <p style="margin-top:0.8rem">
          <span class:calib-pass={Math.abs(deltaPp) <= 5} class:calib-drift={Math.abs(deltaPp) > 5}>
            Tier B calibration: {pct(calibRow.win_rate_b)} ({calibRow.verdict}) — this batch vs Tier B Δ
            {deltaPp > 0 ? "+" : ""}{deltaPp.toFixed(1)}pp {Math.abs(deltaPp) <= 5 ? "✓ PASS" : "⚠ DRIFT"}
          </span>
          <span class="muted">(same scenario config, default-profile calibration baseline)</span>
        </p>
      {/if}
      <div bind:this={chartEl} style="width:100%;height:280px;margin-top:1rem" />
      {#if batch.summary.casualty_bands?.length}
        <h3 style="margin-bottom:0.2rem">Casualty bands — mean alive by side over time</h3>
        <div bind:this={bandsChartEl} style="width:100%;height:260px" />
        <button disabled={!bandsChart} on:click={downloadBandsPng}>⬇ Bands PNG</button>
      {/if}
    {:else if batch.status === "done" || batch.status === "cancelled"}
      <p class="muted">No persisted runs (batch was cancelled before any chunk completed, or errored).</p>
    {/if}

    <p style="margin-top:1rem">
      {#if onOpenArena}
        <button class="primary" disabled={watchBusy} on:click={watchArena}>▶ Watch in Tier B arena</button>
      {/if}
      <button disabled={!chart} on:click={downloadChartPng}>⬇ Survival PNG</button>
      <button disabled={!batch.summary} on:click={downloadResultCard}>⬇ Result card PNG</button>
      <a href={batchExportURL(batch.id, "json")} target="_blank" rel="noreferrer">Export JSON</a>
      ·
      <a href={batchExportURL(batch.id, "csv")} target="_blank" rel="noreferrer">Export runs CSV</a>
    </p>

    <details style="margin-top:0.8rem">
      <summary>Assumptions &amp; reproducibility</summary>
      {#if onOpenInfo}
        <p><button style="padding:0.15rem 0.5rem" on:click={onOpenInfo}>ⓘ How to read this result (model caveats)</button></p>
      {/if}
      <p class="muted">
        Conditional on this stat profile + model, not biological truth. Engine: {batch.engine_version} · preset:
        {scenario?.config?.rules?.preset ?? "—"} · targeting: {scenario?.config?.rules?.targeting ?? "—"} · config hash:
        {scenario?.config_hash ?? "—"}
      </p>
      {#if lowConfidence.length}
        <p class="muted">
          Low-confidence stats in play ({lowConfidence.length}): {lowConfidence.join(", ")}
        </p>
      {/if}
      {#if scenario}<pre class="json">{JSON.stringify(scenario.config, null, 2)}</pre>{/if}
    </details>
  </div>
{/if}

<style>
  .calib-pass { color: var(--good); font-weight: 600; }
  .calib-drift { color: var(--bad); font-weight: 600; }
</style>
