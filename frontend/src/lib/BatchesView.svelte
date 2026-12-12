<script lang="ts">
  import { onMount } from "svelte";
  import { cancelBatch, deleteBatch, listBatches, pct } from "./api";
  import type { Batch } from "./types";

  export let onOpenBatch: (id: number) => void;

  let batches: Batch[] = [];
  let error = "";

  async function load() {
    try {
      batches = await listBatches();
    } catch (e) {
      error = String(e);
    }
  }

  async function act(fn: () => Promise<unknown>) {
    error = "";
    try {
      await fn();
      await load();
    } catch (e) {
      error = String(e);
    }
  }

  onMount(load);
</script>

<div class="card">
  <h2>Batch history</h2>
  {#if error}<p class="error">{error}</p>{/if}
  <table>
    <thead>
      <tr><th>#</th><th>Scenario</th><th>Status</th><th>Runs</th><th>Defender win</th><th>Finished</th><th></th></tr>
    </thead>
    <tbody>
      {#each batches as b}
        <tr on:click={() => onOpenBatch(b.id)}>
          <td>{b.id}</td>
          <td>{b.scenario_name ?? b.scenario_format ?? `scenario ${b.scenario_id}`}{b.solver_id ? ` (solver #${b.solver_id})` : ""}</td>
          <td>{b.status}</td>
          <td>{b.runs_count}/{b.n_runs}</td>
          <td>{b.summary ? pct(b.summary.defender_win_rate) : "—"}</td>
          <td class="muted">{b.finished_at ?? b.created_at}</td>
          <td>
            {#if b.status === "queued" || b.status === "running"}
              <button on:click|stopPropagation={() => act(() => cancelBatch(b.id))}>Cancel</button>
            {:else}
              <button class="danger" on:click|stopPropagation={() => act(() => deleteBatch(b.id))}>Delete</button>
            {/if}
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
  {#if batches.length === 0}<p class="muted">No batches yet — run something from the Solver.</p>{/if}
</div>
