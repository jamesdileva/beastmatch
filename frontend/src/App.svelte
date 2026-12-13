<script lang="ts">
  import { onMount } from "svelte";
  import ArenaView from "./lib/ArenaView.svelte";
  import CalibrationView from "./lib/CalibrationView.svelte";
  import BatchView from "./lib/BatchView.svelte";
  import BatchesView from "./lib/BatchesView.svelte";
  import SolverView from "./lib/SolverView.svelte";
  import SpeciesLibrary from "./lib/SpeciesLibrary.svelte";

  type View = "solver" | "species" | "batches" | "batch" | "arena" | "calibration";
  let view: View = "solver";
  let batchId = 0;
  let replayId = 0;

  function openBatch(id: number) {
    batchId = id;
    view = "batch";
  }

  function openArena(id: number) {
    replayId = id;
    view = "arena";
  }

  onMount(() => {
    const match = location.hash.match(/arena=(\d+)/);
    if (match) openArena(Number(match[1]));
  });
</script>

<header>
  <h1>Beast<span>match</span></h1>
  <nav>
    <button class:active={view === "solver"} on:click={() => (view = "solver")}>Meme Solver</button>
    <button class:active={view === "species"} on:click={() => (view = "species")}>Species Library</button>
    <button class:active={view === "batches" || view === "batch"} on:click={() => (view = "batches")}>Batches</button>
    <button class:active={view === "arena"} on:click={() => (view = "arena")} disabled={replayId === 0}>Live Arena</button>
    <button class:active={view === "calibration"} on:click={() => (view = "calibration")}>Calibration</button>
  </nav>
</header>

<main>
  {#if view === "solver"}
    <SolverView onOpenBatch={openBatch} onOpenArena={openArena} />
  {:else if view === "species"}
    <SpeciesLibrary />
  {:else if view === "batches"}
    <BatchesView onOpenBatch={openBatch} />
  {:else if view === "batch"}
    <BatchView {batchId} onBack={() => (view = "batches")} onOpenArena={openArena} />
  {:else if view === "arena"}
    <ArenaView {replayId} onBack={() => (view = "solver")} />
  {:else if view === "calibration"}
    <CalibrationView />
  {/if}
  <p class="muted" style="text-align:center">
    Results are conditional on the stat profile + Tier A model — see each batch's assumptions drawer.
  </p>
</main>
