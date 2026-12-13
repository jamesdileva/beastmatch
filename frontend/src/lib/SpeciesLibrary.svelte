<script lang="ts">
  import { onMount } from "svelte";
  import { cloneProfile, editStat, listProfiles, listSpecies, resetProfile } from "./api";
  import type { Profile, SpeciesDef } from "./types";

  let profiles: Profile[] = [];
  let profileId: number | null = null;
  let species: SpeciesDef[] = [];
  let error = "";
  let message = "";

  let editSlug = "rat";
  let editKey = "damage_per_hit";
  let editValue = 1;
  let editConfidence: "low" | "med" | "high" = "low";
  let editNote = "";
  let editSource = "";
  let cloneName = "";

  $: current = profiles.find((p) => p.id === profileId);
  $: isDefault = current?.is_default ?? true;
  $: editSpecies = species.find((s) => s.slug === editSlug);
  $: statKeys = editSpecies ? Object.keys(editSpecies.stats) : [];

  async function loadSpecies() {
    if (profileId === null) return;
    species = await listSpecies(profileId);
    if (!species.find((s) => s.slug === editSlug) && species[0]) editSlug = species[0].slug;
  }

  async function onProfileChange() {
    message = "";
    await loadSpecies();
  }

  async function saveEdit() {
    error = "";
    message = "";
    if (profileId === null) return;
    try {
      await editStat(profileId, editSlug, editKey, {
        value: Number(editValue),
        confidence: editConfidence,
        note: editNote,
        source: editSource || null,
      });
      message = `Updated ${editSlug}.${editKey} in ${current?.name}.`;
      await loadSpecies();
    } catch (e) {
      error = String(e);
    }
  }

  async function doClone() {
    error = "";
    try {
      const created = await cloneProfile(profileId!, cloneName || `${current?.name} copy`);
      profiles = await listProfiles();
      profileId = created.id;
      message = `Cloned as ${created.name}.`;
      await loadSpecies();
    } catch (e) {
      error = String(e);
    }
  }

  async function doReset() {
    if (profileId === null) return;
    await resetProfile(profileId);
    message = "Profile reset to seed values.";
    await loadSpecies();
  }

  onMount(async () => {
    profiles = await listProfiles();
    profileId = profiles.find((p) => p.is_default)?.id ?? profiles[0]?.id ?? null;
    await loadSpecies();
  });
</script>

<div class="card">
  <h2>Species Library</h2>
  <div class="controls">
    <label>
      Profile
      <select bind:value={profileId} on:change={onProfileChange}>
        {#each profiles as p}<option value={p.id}>{p.name}{p.is_default ? " (pristine)" : ""}</option>{/each}
      </select>
    </label>
    {#if isDefault}
      <span class="muted">Default is read-only — clone to edit.</span>
      <label>
        Clone name
        <input bind:value={cloneName} placeholder={`${current?.name ?? "Profile"} copy`} />
      </label>
      <button on:click={doClone}>Clone profile</button>
    {:else}
      <button on:click={doReset}>Reset to seed values</button>
    {/if}
  </div>
  {#if error}<p class="error">{error}</p>{/if}
  {#if message}<p style="color: var(--good)">{message}</p>{/if}
</div>

{#if !isDefault && current}
  <div class="card">
    <h2>Edit a stat in {current.name}</h2>
    <div class="controls">
      <label>
        Species
        <select bind:value={editSlug}>
          {#each species as sp}<option value={sp.slug}>{sp.name}</option>{/each}
        </select>
      </label>
      <label>
        Stat
        <select bind:value={editKey}>
          {#each statKeys as k}<option value={k}>{k}</option>{/each}
        </select>
      </label>
      <label>Value <input type="number" step="any" bind:value={editValue} /></label>
      <label>
        Confidence
        <select bind:value={editConfidence}>
          <option value="low">low</option><option value="med">med</option><option value="high">high</option>
        </select>
      </label>
      <label>Source id <input bind:value={editSource} placeholder="src_… (blank = modeled)" /></label>
      <label>Note <input bind:value={editNote} /></label>
      <button class="primary" on:click={saveEdit}>Save stat</button>
    </div>
  </div>
{/if}

{#if species.length === 0}
  <div class="card"><p class="muted">Loading species for this profile…</p></div>
{/if}

{#each species as sp}
  <div class="card">
    <h2 style="text-transform: capitalize">{sp.name} <span class="muted">({sp.slug})</span></h2>
    <p class="muted">
      abilities: {sp.abilities.map((a) => a.type).join(", ") || "—"} · climb: {sp.flags.can_climb ? "yes" : "no"} · fly: {sp.flags.can_fly ? "yes" : "no"}
    </p>
    <table>
      <thead><tr><th>Stat</th><th>Value</th><th>Conf.</th><th>Source</th><th>Note</th></tr></thead>
      <tbody>
        {#each Object.entries(sp.stats) as [key, stat]}
          <tr class="static-row">
            <td>{key}</td>
            <td>{stat.value} {stat.unit}</td>
            <td class="conf-{stat.confidence}">{stat.confidence}</td>
            <td class="muted">{stat.source ?? "modeled"}</td>
            <td class="muted">{stat.note}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/each}
