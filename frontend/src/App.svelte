<script lang="ts">
  import { onMount } from "svelte";
  import ArenaView from "./lib/ArenaView.svelte";
  import BuilderView from "./lib/BuilderView.svelte";
  import CalibrationView from "./lib/CalibrationView.svelte";
  import InfoPanel from "./lib/InfoPanel.svelte";
  import SettingsView from "./lib/SettingsView.svelte";
  import { applyTheme, getTheme, type Theme } from "./lib/theme";
  import SweepsView from "./lib/SweepsView.svelte";
  import BatchView from "./lib/BatchView.svelte";
  import BatchesView from "./lib/BatchesView.svelte";
  import SolverView from "./lib/SolverView.svelte";
  import SpeciesLibrary from "./lib/SpeciesLibrary.svelte";

  type View = "solver" | "builder" | "species" | "batches" | "batch" | "arena" | "calibration" | "sweeps" | "settings";
  let view: View = "solver";
  let batchId = 0;
  let replayId = 0;
  let infoOpen = false;
  const openInfo = () => (infoOpen = true);
  let theme: Theme = getTheme();
  function toggleTheme() {
    theme = theme === "dark" ? "light" : "dark";
    applyTheme(theme);
  }

  function openBatch(id: number) {
    batchId = id;
    view = "batch";
  }

  function openArena(id: number) {
    replayId = id;
    view = "arena";
  }

  function onKeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement | null;
    const tag = target?.tagName ?? "";
    if (e.key === "Escape") {
      infoOpen = false;
      return;
    }
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || target?.isContentEditable) return;
    if (e.key === "?") {
      infoOpen = true;
      return;
    }
    const views: Record<string, View> = {
      "1": "solver",
      "2": "species",
      "3": "batches",
      "4": "calibration",
      "5": "builder",
      "6": "sweeps",
    };
    const next = views[e.key];
    if (next) view = next;
  }

  onMount(() => {
    const match = location.hash.match(/arena=(\d+)/);
    if (match) openArena(Number(match[1]));
    window.addEventListener("keydown", onKeydown);
    return () => window.removeEventListener("keydown", onKeydown);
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
    <button class:active={view === "builder"} on:click={() => (view = "builder")}>Builder</button>
    <button class:active={view === "sweeps"} on:click={() => (view = "sweeps")}>Sweeps</button>
    <button class:active={view === "settings"} on:click={() => (view = "settings")}>Settings</button>
    <button on:click={openInfo} title="Model caveats and how to read results">ⓘ Caveats</button>
    <button on:click={toggleTheme} title="Toggle theme">{theme === "dark" ? "☀ Light" : "☾ Dark"}</button>
  </nav>
</header>

<main>
  {#if view === "solver"}
    <SolverView onOpenBatch={openBatch} onOpenArena={openArena} onOpenInfo={openInfo} />
  {:else if view === "species"}
    <SpeciesLibrary />
  {:else if view === "batches"}
    <BatchesView onOpenBatch={openBatch} />
  {:else if view === "batch"}
    <BatchView {batchId} onBack={() => (view = "batches")} onOpenArena={openArena} onOpenInfo={openInfo} />
  {:else if view === "arena"}
    <ArenaView {replayId} onBack={() => (view = "solver")} />
  {:else if view === "calibration"}
    <CalibrationView />
  {:else if view === "builder"}
    <BuilderView onOpenBatch={openBatch} onOpenArena={openArena} />
  {:else if view === "sweeps"}
    <SweepsView onOpenInfo={openInfo} />
  {:else if view === "settings"}
    <SettingsView onOpenInfo={openInfo} onThemeChange={(t) => (theme = t)} />
  {/if}
  <InfoPanel open={infoOpen} onClose={() => (infoOpen = false)} />
  <p class="muted" style="text-align:center">
    Results are conditional on the stat profile + Tier A model — see each batch's assumptions drawer.
  </p>
</main>
