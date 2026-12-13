<script lang="ts">
  import * as echarts from "echarts";
  import { onDestroy, onMount } from "svelte";
  import BatchView from "./BatchView.svelte";
  import { buildMemeConfig } from "./scenario";
  import { chartInk, chartMuted } from "./theme";
  import { getRunDefaults } from "./settings";
  import {
    cancelSolver,
    createBatch,
    createReplay,
    createScenario,
    createSolver,
    getSolver,
    listProfiles,
    memeCounts,
    pct,
    subscribeJob,
  } from "./api";
  import type { Profile, SolverRanking } from "./types";

  export let onOpenBatch: (id: number) => void;
  export let onOpenArena: ((replayId: number) => void) | undefined = undefined;
  export let onOpenInfo: (() => void) | undefined = undefined;

  let counts: Record<string, number> = {};
  let speciesOrder: string[] = [];
  let selected: string[] = [];
  let profiles: Profile[] = [];
  let profileId: number | null = null;
  const runDefaults = getRunDefaults();
  let preset = runDefaults.defaultPreset;
  let targeting = runDefaults.defaultTargeting;
  let ratOverrideOn = false;
  let ratAggression = 1;
  let attackersAllied = true;
  let nRuns = runDefaults.defaultRuns;
  let seed = runDefaults.defaultSeed;
  let error = "";
  let busy = false;
  let pairProgress: { done: number; total: number } | null = null;
  let solverProgress: { done: number; total: number } | null = null;
  let openBatchId: number | null = null;
  let rankings: SolverRanking[] | null = null;
  let solverId: number | null = null;
  let heatEl: HTMLDivElement;
  let heatChart: any = null;
  let unsubscribers: Array<() => void> = [];

  function toggle(slug: string) {
    if (selected.includes(slug)) {
      selected = selected.filter((s) => s !== slug);
    } else if (selected.length < 2) {
      selected = [...selected, slug];
    }
  }

  function buildConfig(pair: string[]) {
    return buildMemeConfig(speciesOrder, counts, pair, {
      preset,
      targeting,
      aggressionOverrides: ratOverrideOn ? { rat: ratAggression } : {},
      attackersAllied: attackersAllied,
    });
  }

  async function runPair() {
    error = "";
    busy = true;
    pairProgress = null;
    try {
      const batch = await createBatch({
        config: buildConfig(selected),
        profile_id: profileId,
        n_runs: nRuns,
        seed,
        workers: 0,
      });
      openBatchId = batch.id;
      unsubscribers.push(
        subscribeJob(
          "batches",
          batch.id,
          (snap) => (pairProgress = { done: snap.done, total: snap.total }),
          () => (busy = false),
        ),
      );
    } catch (e) {
      error = String(e);
      busy = false;
    }
  }

  async function watchSelected() {
    error = "";
    busy = true;
    try {
      const scenario = await createScenario("arena-watch", buildConfig(selected));
      const replay = await createReplay({ scenario_id: scenario.id, profile_id: profileId, seed });
      onOpenArena?.(replay.id);
    } catch (e) {
      error = String(e);
    } finally {
      busy = false;
    }
  }

  async function runAll() {
    error = "";
    busy = true;
    rankings = null;
    solverProgress = null;
    try {
      const job = await createSolver({
        profile_id: profileId,
        n_runs: nRuns,
        seed,
        preset,
        targeting,
        aggression_overrides: ratOverrideOn ? { rat: ratAggression } : {},
        attackers_allied: attackersAllied,
      });
      solverId = job.id;
      unsubscribers.push(
        subscribeJob(
          "solver",
          job.id,
          (snap) => (solverProgress = { done: snap.done, total: snap.total }),
          async () => {
            busy = false;
            const payload = await getSolver(job.id);
            rankings = payload.rankings;
          },
        ),
      );
    } catch (e) {
      error = String(e);
      busy = false;
    }
  }

  async function doCancelSolver() {
    if (solverId === null) return;
    try {
      await cancelSolver(solverId);
    } catch (e) {
      error = String(e);
    }
  }

  function downloadHeatmapPng() {
    if (!heatChart) return;
    const a = document.createElement("a");
    a.href = heatChart.getDataURL({
      type: "png",
      pixelRatio: 2,
      backgroundColor: document.documentElement.dataset.theme === "light" ? "#ffffff" : "#12141a",
    });
    a.download = "meme-solver-heatmap.png";
    a.click();
  }

  function renderHeatmap() {
    if (!heatEl || !rankings) return;
    heatChart ??= echarts.init(heatEl);
    const indexOf = new Map(speciesOrder.map((s, i) => [s, i]));
    const byPair = new Map<string, SolverRanking>();
    for (const r of rankings) {
      const [a, b] = [...r.defenders].sort((x, y) => speciesOrder.indexOf(x) - speciesOrder.indexOf(y));
      byPair.set(`${a}+${b}`, r);
    }
    const data: any[] = [];
    for (const r of rankings) {
      const sorted = [...r.defenders].sort((x, y) => speciesOrder.indexOf(x) - speciesOrder.indexOf(y));
      const [a, b] = sorted;
      data.push({
        value: [indexOf.get(a), indexOf.get(b), Math.round((r.win_rate ?? 0) * 1000) / 10],
        batchId: r.batch_id,
        label: `${a}+${b}`,
      });
      data.push({
        value: [indexOf.get(b), indexOf.get(a), Math.round((r.win_rate ?? 0) * 1000) / 10],
        batchId: r.batch_id,
        label: `${a}+${b}`,
      });
    }
    heatChart.setOption({
      backgroundColor: "transparent",
      textStyle: { color: chartInk() },
      tooltip: { formatter: (p: any) => `${p.data.label}: ${p.value[2]}% — click to open batch` },
      grid: { left: 70, right: 24, top: 36, bottom: 70 },
      xAxis: { type: "category", data: speciesOrder, splitArea: { show: true }, axisLabel: { color: chartMuted(), rotate: 35 } },
      yAxis: { type: "category", data: speciesOrder, splitArea: { show: true }, axisLabel: { color: chartMuted() } },
      visualMap: {
        min: 0,
        max: 100,
        calculable: true,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        inRange: { color: ["#e05d5d", "#e8b34b", "#58c472"] },
        textStyle: { color: chartMuted() },
      },
      series: [{ type: "heatmap", data, label: { show: false }, emphasis: { itemStyle: { shadowBlur: 8 } } }],
    });
    heatChart.off("click");
    heatChart.on("click", (params: any) => {
      if (params.data?.batchId) onOpenBatch(params.data.batchId);
    });
  }

  $: if (rankings && heatEl) renderHeatmap();

  onMount(async () => {
    try {
      const meme = await memeCounts();
      counts = meme.counts;
      speciesOrder = meme.species;
      profiles = await listProfiles();
      profileId = profiles.find((p) => p.is_default)?.id ?? null;
    } catch (e) {
      error = String(e);
    }
  });
  onDestroy(() => unsubscribers.forEach((u) => u()));
</script>

{#if openBatchId !== null}
  <BatchView batchId={openBatchId} onBack={() => (openBatchId = null)} {onOpenArena} {onOpenInfo} />
{:else}
<div class="card">
  <h2>Meme Solver — pick 2 defenders</h2>
  <p class="muted">
    You + your 2 picks vs the other 7 groups. Counts:
    {speciesOrder.map((s) => `${s} ×${counts[s]}`).join(" · ")}
  </p>
  <div class="grid-cards">
    {#each speciesOrder as slug}
      <button class="species-card" class:selected={selected.includes(slug)} on:click={() => toggle(slug)}>
        <div class="name">{slug}</div>
        <div class="count">×{counts[slug]}</div>
        <div class="muted">{selected.includes(slug) ? "defending you" : "attacking"}</div>
      </button>
    {/each}
  </div>
  <p class="muted">Selected: {selected.length === 2 ? selected.join(" + ") : `${selected.length}/2 picked`}</p>

  <div class="controls" style="margin-top:0.8rem">
    <label>
      Profile
      <select bind:value={profileId}>
        {#each profiles as p}<option value={p.id}>{p.name}</option>{/each}
      </select>
    </label>
    <label>
      Preset
      <select bind:value={preset}>
        <option value="meme_canon">Meme Canon (agg 1.0, no morale)</option>
        <option value="realistic">Realistic</option>
        <option value="custom">Custom</option>
      </select>
    </label>
    <label>
      Targeting
      <select bind:value={targeting}>
        <option value="nearest">nearest</option>
        <option value="you_first">you_first</option>
        <option value="weakest_first">weakest_first</option>
      </select>
    </label>
    <label>Runs <input type="number" min="1" bind:value={nRuns} /></label>
    <label>Seed <input type="number" bind:value={seed} /></label>
    <label style="flex-direction:row;align-items:center;gap:0.4rem">
      <input type="checkbox" bind:checked={ratOverrideOn} /> rat aggression override
      <input type="range" min="0" max="1" step="0.05" bind:value={ratAggression} disabled={!ratOverrideOn} />
      {ratAggression.toFixed(2)}
    </label>
    <label style="flex-direction:row;align-items:center;gap:0.4rem" title="Off = each attacker species is its own faction and fights the others too">
      <input type="checkbox" bind:checked={attackersAllied} /> attackers allied
    </label>
  </div>
  <div style="display:flex;gap:0.6rem;margin-top:1rem">
    <button class="primary" disabled={selected.length !== 2 || busy} on:click={runPair}>Run selected pair</button>
    <button disabled={busy} on:click={runAll}>Run all 36 pairs</button>
    {#if onOpenArena}
      <button disabled={selected.length !== 2 || busy} on:click={watchSelected}>▶ Watch Tier B</button>
    {/if}
  </div>
  {#if pairProgress}
    <p class="muted">Pair batch: {pairProgress.done}/{pairProgress.total} runs</p>
    <progress value={pairProgress.done} max={pairProgress.total} />
  {/if}
  {#if solverProgress}
    <p class="muted">Solver: {solverProgress.done}/{solverProgress.total} runs</p>
    <progress value={solverProgress.done} max={solverProgress.total} />
    {#if busy && solverId !== null}
      <button class="danger" on:click={doCancelSolver} style="margin-top:0.4rem">Cancel solver</button>
    {/if}
  {/if}
  {#if error}<p class="error">{error}</p>{/if}
  <p class="muted" style="margin-top:0.6rem">
    Tier A is fast cohort arithmetic, calibrated against the spatial Tier B — rat-defender and aerial pairs are known
    optimistic regimes.
    {#if onOpenInfo}<button style="padding:0.1rem 0.5rem" on:click={onOpenInfo}>ⓘ Model caveats</button>{/if}
  </p>
</div>

{#if rankings}
  <div class="card">
    <h2>All 36 pairs — ranking (click a row or heatmap cell for its batch)</h2>
    <button disabled={!heatChart} on:click={downloadHeatmapPng} style="margin-bottom:0.6rem">⬇ Heatmap PNG</button>
    <div bind:this={heatEl} style="width:100%;height:440px" />
    <table>
      <thead><tr><th>#</th><th>Defenders</th><th>Win %</th><th>95% CI</th><th>You survive avg</th><th>Outcomes</th></tr></thead>
      <tbody>
        {#each rankings as r}
          <tr on:click={() => onOpenBatch(r.batch_id)}>
            <td>{r.rank}</td>
            <td>{r.defenders.join(" + ")}</td>
            <td><strong>{pct(r.win_rate)}</strong></td>
            <td class="muted">{pct(r.ci_low)} – {pct(r.ci_high)}</td>
            <td>{r.you_survival_mean_s?.toFixed(0) ?? "—"}s</td>
            <td class="muted">{r.outcomes ? Object.entries(r.outcomes).map(([k, v]) => `${k} ${v}`).join(" · ") : "—"}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="muted">Conditional on the selected profile/stat blocks + Tier A model. Smaller n → wider CIs; check the batch assumptions drawer.</p>
  </div>
{/if}
{/if}
