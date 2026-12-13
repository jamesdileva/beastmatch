<script lang="ts">
  import * as echarts from "echarts";
  import { onDestroy, onMount } from "svelte";
  import { getSweep, listProfiles, listSpecies, memeCounts, startSweep } from "./api";
  import { build1v1Config, buildMemeConfig } from "./scenario";
  import { chartGrid, chartInk, chartMuted } from "./theme";
  import type { Profile, SweepPayload } from "./types";

  export let onOpenInfo: (() => void) | undefined = undefined;

  let orders: string[] = [];
  let allSpecies: string[] = [];
  let counts: Record<string, number> = {};
  let profiles: Profile[] = [];
  let profileId: number | null = null;
  let error = "";

  // meme pair (aggression + tornado base)
  let pairA = "hawk";
  let pairB = "rat";
  // aggression sweep
  let aggSpecies = "rat";
  let aggValuesText = "0,0.25,0.5,0.75,1";
  let aggN = 100;
  // count sweep
  let defSpecies = "lion";
  let defCount = 4;
  let attSpecies = "rat";
  let countsText = "100,500,1000,5000,10000";
  let countN = 100;
  // tornado
  let tornadoN = 50;

  let seed = 42;
  let active: SweepPayload | null = null;
  let pollTimer: ReturnType<typeof setInterval> | undefined;
  let aggChartEl: HTMLDivElement;
  let countChartEl: HTMLDivElement;
  let tornadoChartEl: HTMLDivElement;
  let aggChart: any = null;
  let countChart: any = null;
  let tornadoChart: any = null;

  const busy = () => active !== null && (active.status === "queued" || active.status === "running");

  function parseFloats(text: string): number[] {
    return text.split(",").map((s) => Number(s.trim())).filter((v) => Number.isFinite(v));
  }
  function parseInts(text: string): number[] {
    return text.split(",").map((s) => parseInt(s.trim(), 10)).filter((v) => Number.isFinite(v) && v > 0);
  }

  async function launch(kind: string, body: Record<string, unknown>) {
    error = "";
    try {
      active = await startSweep({ kind, ...body } as any);
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(async () => {
        if (!active) return;
        try {
          active = await getSweep(active.id);
          if (!busy()) {
            if (pollTimer) clearInterval(pollTimer);
            renderActive();
          }
        } catch {
          /* keep polling */
        }
      }, 2000);
    } catch (e) {
      error = String(e);
    }
  }

  function memeConfig() {
    return buildMemeConfig(orders, counts, [pairA, pairB], {});
  }

  function renderActive() {
    if (!active?.results) return;
    if (active.kind === "aggression") renderLine(aggChartEl, "agg", active.results.points, "aggression", "defender_win_rate");
    else if (active.kind === "count") renderLine(countChartEl, "count", active.results.points, "count", "attacker_win_rate");
    else if (active.kind === "tornado") renderTornado();
  }

  function renderLine(el: HTMLDivElement, which: string, points: any[], xKey: string, yKey: string) {
    if (!el) return;
    let chart = which === "agg" ? aggChart : countChart;
    chart ??= echarts.init(el);
    if (which === "agg") aggChart = chart;
    else countChart = chart;
    const xs = points.map((p) => p[xKey]);
    const ys = points.map((p) => Math.round(p[yKey] * 1000) / 10);
    const lo = points.map((p) => Math.round(p.ci_low * 1000) / 10);
    const hi = points.map((p) => Math.round(p.ci_high * 1000) / 10);
    chart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: chartInk() },
      tooltip: { trigger: "axis" },
      legend: { textStyle: { color: chartMuted() } },
      grid: { left: 54, right: 18, top: 34, bottom: 44 },
      xAxis: { type: "category", name: xKey, data: xs, axisLabel: { color: chartMuted() } },
      yAxis: { type: "value", name: "win %", min: 0, max: 100, axisLabel: { color: chartMuted() }, splitLine: { lineStyle: { color: chartGrid() } } },
      series: [
        { name: "win %", type: "line", data: ys, smooth: true, itemStyle: { color: "#e8b34b" }, lineStyle: { width: 2.5 } },
        { name: "CI low", type: "line", data: lo, symbol: "none", lineStyle: { color: "#4f9dde", type: "dashed" }, itemStyle: { color: "#4f9dde" } },
        { name: "CI high", type: "line", data: hi, symbol: "none", lineStyle: { color: "#4f9dde", type: "dashed" }, itemStyle: { color: "#4f9dde" } },
      ],
    });
  }

  function renderTornado() {
    if (!tornadoChartEl || !active?.results) return;
    tornadoChart ??= echarts.init(tornadoChartEl);
    const rows = [...(active.results.rows ?? [])].reverse();
    tornadoChart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: chartInk() },
      tooltip: {},
      grid: { left: 190, right: 70, top: 16, bottom: 36 },
      xAxis: { type: "value", name: "swing (pp)", axisLabel: { color: chartMuted() }, splitLine: { lineStyle: { color: chartGrid() } } },
      yAxis: { type: "category", data: rows.map((r: any) => `${r.species}.${r.stat}`), axisLabel: { color: chartInk() } },
      series: [
        {
          type: "bar",
          data: rows.map((r: any) => Math.round(r.swing * 1000) / 10),
          itemStyle: { color: "#e8b34b" },
          label: { show: true, position: "right", color: chartInk(), formatter: (p: any) => `${p.value}pp` },
        },
      ],
    });
  }

  onMount(async () => {
    try {
      const meme = await memeCounts();
      orders = meme.species;
      counts = meme.counts;
      allSpecies = (await listSpecies()).map((s) => s.slug);
      profiles = await listProfiles();
      profileId = profiles.find((p) => p.is_default)?.id ?? null;
    } catch (e) {
      error = String(e);
    }
  });
  onDestroy(() => {
    if (pollTimer) clearInterval(pollTimer);
  });
</script>

<div class="card">
  <h2>Sweeps &amp; Sensitivity</h2>
  <p class="muted">
    Tier A parameter explorations on a profile. Common random seeds per point (paired comparisons).
    {#if onOpenInfo}<button style="padding:0.1rem 0.5rem" on:click={onOpenInfo}>ⓘ Model caveats</button>{/if}
  </p>
  <div class="controls">
    <label>Profile <select bind:value={profileId}>{#each profiles as p}<option value={p.id}>{p.name}</option>{/each}</select></label>
    <label>Seed <input type="number" bind:value={seed} /></label>
  </div>
  {#if error}<p class="error">{error}</p>{/if}
  {#if active}<p class="muted">sweep #{active.id} ({active.kind}): <strong>{active.status}</strong>{active.error ? ` — ${active.error}` : ""}</p>{/if}
</div>

<div class="card">
  <h2>Aggression sweep</h2>
  <div class="controls">
    <label>Defender A <select bind:value={pairA}>{#each orders as s}<option value={s}>{s}</option>{/each}</select></label>
    <label>Defender B <select bind:value={pairB}>{#each orders as s}<option value={s}>{s}</option>{/each}</select></label>
    <label>Species <select bind:value={aggSpecies}>{#each orders as s}<option value={s}>{s}</option>{/each}</select></label>
    <label>Values (comma) <input style="width:16rem" bind:value={aggValuesText} /></label>
    <label>Runs/point <input type="number" min="1" bind:value={aggN} /></label>
    <button class="primary" disabled={busy()} on:click={() => launch("aggression", { config: memeConfig(), profile_id: profileId, species: aggSpecies, values: parseFloats(aggValuesText), n_runs: aggN, seed })}>Run aggression sweep</button>
  </div>
  <div bind:this={aggChartEl} style="width:100%;height:300px;margin-top:0.8rem" />
</div>

<div class="card">
  <h2>Count break-even (1v1)</h2>
  <div class="controls">
    <label>Defender <select bind:value={defSpecies}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select></label>
    <label>Count <input type="number" min="1" bind:value={defCount} /></label>
    <label>Attacker <select bind:value={attSpecies}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select></label>
    <label>Counts (comma) <input style="width:16rem" bind:value={countsText} /></label>
    <label>Runs/point <input type="number" min="1" bind:value={countN} /></label>
    <button class="primary" disabled={busy()} on:click={() => launch("count", { config: build1v1Config(defSpecies, defCount, attSpecies, 1), profile_id: profileId, species: attSpecies, counts: parseInts(countsText), side_name: "attackers", n_runs: countN, seed })}>Run count sweep</button>
  </div>
  <div bind:this={countChartEl} style="width:100%;height:300px;margin-top:0.8rem" />
</div>

<div class="card">
  <h2>Sensitivity tornado (low-confidence drivers)</h2>
  <p class="muted">One-at-a-time ±50% perturbations of curated stats on the meme pair above. Swing = win-rate range in pp.</p>
  <div class="controls">
    <label>Runs/point <input type="number" min="1" bind:value={tornadoN} /></label>
    <button class="primary" disabled={busy()} on:click={() => launch("tornado", { config: memeConfig(), profile_id: profileId, n_runs: tornadoN, seed })}>Run tornado</button>
  </div>
  <div bind:this={tornadoChartEl} style="width:100%;height:420px;margin-top:0.8rem" />
  {#if active?.kind === "tornado" && active.results}
    <p class="muted">Base defender win rate: {(100 * (active.results.base_win_rate ?? 0)).toFixed(1)}%</p>
  {/if}
</div>
