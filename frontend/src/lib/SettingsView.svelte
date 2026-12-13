<script lang="ts">
  import { onMount } from "svelte";
  import { getServerSettings } from "./api";
  import { getRunDefaults, saveRunDefaults } from "./settings";
  import { applyTheme, getTheme, type Theme } from "./theme";
  import type { ServerSettings } from "./types";

  export let onOpenInfo: (() => void) | undefined = undefined;
  export let onThemeChange: ((theme: Theme) => void) | undefined = undefined;

  let server: ServerSettings | null = null;
  let error = "";
  let message = "";
  let theme: Theme = getTheme();
  let defaults = getRunDefaults();

  function onThemeSelect() {
    applyTheme(theme);
    onThemeChange?.(theme);
  }

  function saveDefaults() {
    saveRunDefaults(defaults);
    message = "Run defaults saved (used as initial values in Solver/Builder).";
  }

  onMount(async () => {
    try {
      server = await getServerSettings();
    } catch (e) {
      error = String(e);
    }
  });
</script>

<div class="card">
  <h2>Settings &amp; About</h2>
  {#if error}<p class="error">{error}</p>{/if}
  {#if server}
    <div class="stat-grid">
      <div><div class="label">App version</div><div class="big-stat">{server.app_version}</div></div>
      <div><div class="label">Engine</div><div class="big-stat" style="font-size:1.2rem">{server.engine_version}</div></div>
      <div><div class="label">Schema</div><div class="big-stat">v{server.schema_version}</div></div>
    </div>
    <p class="muted" style="margin-top:0.8rem">
      Data directory: <code>{server.data_dir}</code><br />
      Database: <code>{server.db_path}</code><br />
      Log file: <code>{server.log_path}</code> (rotating; check here first when something breaks)
    </p>
  {/if}
  <p class="muted">
    Beastmatch is a local “who wins?” matchup simulator: fast Tier A Monte Carlo answers, watchable Tier B arena
    replays, SQLite profiles with per-stat provenance. All results are conditional on stat blocks + model — see the
    caveats panel for how each engine decides fights and where they known to diverge.
    {#if onOpenInfo}<button style="padding:0.1rem 0.5rem" on:click={onOpenInfo}>ⓘ Open caveats</button>{/if}
  </p>
</div>

<div class="card">
  <h2>Run defaults</h2>
  <div class="controls">
    <label>Default runs <input type="number" min="1" bind:value={defaults.defaultRuns} /></label>
    <label>Default seed <input type="number" bind:value={defaults.defaultSeed} /></label>
    <label>Default preset
      <select bind:value={defaults.defaultPreset}>
        <option value="meme_canon">Meme Canon</option><option value="realistic">Realistic</option><option value="custom">Custom</option>
      </select>
    </label>
    <label>Default targeting
      <select bind:value={defaults.defaultTargeting}>
        <option value="nearest">nearest</option><option value="you_first">you_first</option><option value="weakest_first">weakest_first</option>
      </select>
    </label>
    <button class="primary" on:click={saveDefaults}>Save defaults</button>
  </div>
  {#if message}<p style="color: var(--good)">{message}</p>{/if}
</div>

<div class="card">
  <h2>Appearance &amp; shortcuts</h2>
  <div class="controls">
    <label>Theme
      <select bind:value={theme} on:change={onThemeSelect}>
        <option value="dark">Dark</option><option value="light">Light</option>
      </select>
    </label>
  </div>
  <p class="muted" style="margin-top:0.8rem">
    Keyboard: <code>1</code> Solver · <code>2</code> Species · <code>3</code> Batches · <code>4</code> Calibration ·
    <code>5</code> Builder · <code>6</code> Sweeps · <code>?</code> caveats · <code>Esc</code> close panel ·
    <code>Space</code> play/pause in arena. Shortcuts are disabled while typing in a field.
  </p>
</div>

<style>
  .label { color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; }
</style>
