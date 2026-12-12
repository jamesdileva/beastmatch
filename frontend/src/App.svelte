<script lang="ts">
  import BatchView from "./lib/BatchView.svelte";
  import BatchesView from "./lib/BatchesView.svelte";
  import SolverView from "./lib/SolverView.svelte";
  import SpeciesLibrary from "./lib/SpeciesLibrary.svelte";

  type View = "solver" | "species" | "batches" | "batch";
  let view: View = "solver";
  let batchId = 0;

  function openBatch(id: number) {
    batchId = id;
    view = "batch";
  }
</script>

<header>
  <h1>Beast<span>match</span></h1>
  <nav>
    <button class:active={view === "solver"} on:click={() => (view = "solver")}>Meme Solver</button>
    <button class:active={view === "species"} on:click={() => (view = "species")}>Species Library</button>
    <button class:active={view === "batches" || view === "batch"} on:click={() => (view = "batches")}>Batches</button>
  </nav>
</header>

<main>
  {#if view === "solver"}
    <SolverView onOpenBatch={openBatch} />
  {:else if view === "species"}
    <SpeciesLibrary />
  {:else if view === "batches"}
    <BatchesView onOpenBatch={openBatch} />
  {:else if view === "batch"}
    <BatchView {batchId} onBack={() => (view = "batches")} />
  {/if}
  <p class="muted" style="text-align:center">
    Results are conditional on the stat profile + Tier A model — see each batch's assumptions drawer.
  </p>
</main>
