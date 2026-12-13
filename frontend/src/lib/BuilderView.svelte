<script lang="ts">
  import { onMount } from "svelte";
  import { createBatch, createReplay, listProfiles, listSpecies, memeCounts } from "./api";
  import { build1v1Config, buildMemeConfig } from "./scenario";
  import { getRunDefaults } from "./settings";
  import type { Profile } from "./types";

  export let onOpenBatch: (id: number) => void;
  export let onOpenArena: (replayId: number) => void;

  type Group = { species: string; count: number };
  type Side = { name: string; role: string; includeYou: boolean; groups: Group[] };

  let orders: string[] = [];
  let allSpecies: string[] = [];
  let counts: Record<string, number> = {};
  let profiles: Profile[] = [];
  let profileId: number | null = null;
  type FormatTab = "meme" | "1v1" | "teams" | "ffa";
  let formatTab: FormatTab = "teams";
  const runDefaults = getRunDefaults();
  let preset = runDefaults.defaultPreset;
  let targeting = runDefaults.defaultTargeting;
  let allied = true;
  let nRuns = runDefaults.defaultRuns;
  let seed = runDefaults.defaultSeed;
  let busy = false;
  let error = "";

  // meme
  let memeA = "hawk";
  let memeB = "rat";
  // 1v1
  let oneDef = "lion";
  let oneDefCount = 4;
  let oneAtt = "wolf";
  let oneAttCount = 15;
  // teams
  let sides: Side[] = [
    { name: "defenders", role: "defend", includeYou: true, groups: [{ species: "lion", count: 4 }] },
    {
      name: "attackers",
      role: "attack",
      includeYou: false,
      groups: [
        { species: "wolf", count: 15 },
        { species: "rat", count: 500 },
      ],
    },
  ];
  // ffa
  let ffaGroups: Group[] = [
    { species: "lion", count: 4 },
    { species: "wolf", count: 15 },
    { species: "rat", count: 500 },
  ];

  const tabs: FormatTab[] = ["meme", "1v1", "teams", "ffa"];

  function rulesBase(extra: Record<string, unknown> = {}) {
    return {
      win_condition: "elimination",
      time_cap_s: 1800,
      attackers_allied: allied,
      targeting,
      arena: { size_m: 800, spawn_radius_m: 300, terrain: "open" },
      preset,
      aggression_global: null,
      aggression_overrides: {},
      morale_break_threshold: 0.5,
      arrival_spread: 0.1,
      engagement_efficiency: 1.0,
      target_switch_delay: 0.0,
      ...extra,
    };
  }

  function buildConfig(): any {
    if (formatTab === "meme") {
      return buildMemeConfig(orders, counts, [memeA, memeB], { preset, targeting, attackersAllied: allied });
    }
    if (formatTab === "1v1") {
      return build1v1Config(oneDef, oneDefCount, oneAtt, oneAttCount, preset);
    }
    if (formatTab === "ffa") {
      return {
        format: "ffa",
        rules: rulesBase({ attackers_allied: false }),
        sides: ffaGroups
          .filter((g) => g.count > 0)
          .map((g) => ({ name: `ffa:${g.species}`, role: "attack", include_you: false, groups: [g] })),
      };
    }
    return {
      format: "teams",
      rules: rulesBase(),
      sides: sides
        .map((s) => ({
          name: s.name || "side",
          role: s.role,
          include_you: s.includeYou,
          groups: s.groups.filter((g) => g.count > 0),
        }))
        .filter((s) => s.groups.length > 0 || s.include_you),
    };
  }

  async function runTierA() {
    error = "";
    busy = true;
    try {
      const batch = await createBatch({ config: buildConfig(), profile_id: profileId, n_runs: nRuns, seed, workers: 0 });
      onOpenBatch(batch.id);
    } catch (e) {
      error = String(e);
    } finally {
      busy = false;
    }
  }

  async function watchTierB() {
    error = "";
    busy = true;
    try {
      const replay = await createReplay({ config: buildConfig(), profile_id: profileId, seed });
      onOpenArena(replay.id);
    } catch (e) {
      error = String(e);
    } finally {
      busy = false;
    }
  }

  function addGroup(side: Side) {
    side.groups = [...side.groups, { species: orders[0] ?? "rat", count: 1 }];
  }
  function removeGroup(side: Side, idx: number) {
    side.groups = side.groups.filter((_, i) => i !== idx);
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
</script>

<div class="card">
  <h2>Scenario Builder</h2>
  <p class="muted">Arbitrary teams, 1v1, meme pick-2, or free-for-all. Runs Tier A batches or launches the Tier B arena.</p>
  <div style="display:flex;gap:0.4rem;margin-bottom:1rem">
    {#each tabs as tab}
      <button class:active={formatTab === tab} on:click={() => (formatTab = tab)}>{tab === "meme" ? "Meme Pick-2" : tab.toUpperCase()}</button>
    {/each}
  </div>

  <div class="controls" style="margin-bottom:1rem">
    <label>Preset
      <select bind:value={preset}>
        <option value="meme_canon">Meme Canon</option><option value="realistic">Realistic</option><option value="custom">Custom</option>
      </select>
    </label>
    <label>Targeting
      <select bind:value={targeting}>
        <option value="nearest">nearest</option><option value="you_first">you_first</option><option value="weakest_first">weakest_first</option>
      </select>
    </label>
    <label>Profile
      <select bind:value={profileId}>{#each profiles as p}<option value={p.id}>{p.name}</option>{/each}</select>
    </label>
    <label>Runs (Tier A) <input type="number" min="1" bind:value={nRuns} /></label>
    <label>Seed <input type="number" bind:value={seed} /></label>
    <label style="flex-direction:row;align-items:center;gap:0.35rem">
      <input type="checkbox" bind:checked={allied} /> attackers allied (meme/teams)
    </label>
  </div>

  {#if formatTab === "meme"}
    <div class="controls">
      <label>Defender A <select bind:value={memeA}>{#each orders as s}<option value={s}>{s} ×{counts[s]}</option>{/each}</select></label>
      <label>Defender B <select bind:value={memeB}>{#each orders as s}<option value={s}>{s} ×{counts[s]}</option>{/each}</select></label>
      <span class="muted">Other 7 groups attack (allied checkbox off = each attacker species fights independently too).</span>
    </div>
  {:else if formatTab === "1v1"}
    <div class="controls">
      <label>Defender <select bind:value={oneDef}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select></label>
      <label>Count <input type="number" min="1" bind:value={oneDefCount} /></label>
      <span class="muted">vs</span>
      <label>Attacker <select bind:value={oneAtt}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select></label>
      <label>Count <input type="number" min="1" bind:value={oneAttCount} /></label>
    </div>
  {:else if formatTab === "teams"}
    {#each sides as side, si}
      <div style="border:1px solid var(--border);border-radius:8px;padding:0.7rem;margin-bottom:0.7rem">
        <div class="controls" style="margin-bottom:0.5rem">
          <label>Side name <input bind:value={side.name} /></label>
          <label>Role
            <select bind:value={side.role}><option value="defend">defend</option><option value="attack">attack</option><option value="neutral">neutral</option></select>
          </label>
          <label style="flex-direction:row;align-items:center;gap:0.35rem"><input type="checkbox" bind:checked={side.includeYou} /> include you</label>
          <button on:click={() => addGroup(side)}>+ group</button>
          <button class="danger" disabled={sides.length <= 2} on:click={() => (sides = sides.filter((_, i) => i !== si))}>remove side</button>
        </div>
        {#each side.groups as group, gi}
          <div class="controls" style="margin-bottom:0.35rem">
            <select bind:value={group.species}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select>
            <span class="muted">×</span>
            <input type="number" min="1" style="width:6rem" bind:value={group.count} />
            <button disabled={side.groups.length <= 1} on:click={() => removeGroup(side, gi)}>×</button>
          </div>
        {/each}
      </div>
    {/each}
    <button on:click={() => (sides = [...sides, { name: `side${sides.length + 1}`, role: "attack", includeYou: false, groups: [{ species: "wolf", count: 5 }] }])}>+ side</button>
  {:else if formatTab === "ffa"}
    <p class="muted">Free-for-all: every species is its own faction. Results report the last species standing (and last cohort).</p>
    {#each ffaGroups as group, gi}
      <div class="controls" style="margin-bottom:0.35rem">
        <select bind:value={group.species}>{#each allSpecies as s}<option value={s}>{s}</option>{/each}</select>
        <span class="muted">×</span>
        <input type="number" min="1" style="width:6rem" bind:value={group.count} />
        <button disabled={ffaGroups.length <= 2} on:click={() => (ffaGroups = ffaGroups.filter((_, i) => i !== gi))}>×</button>
      </div>
    {/each}
    <button on:click={() => (ffaGroups = [...ffaGroups, { species: "bear", count: 3 }])}>+ species</button>
  {/if}

  <div style="display:flex;gap:0.6rem;margin-top:1.2rem">
    <button class="primary" disabled={busy} on:click={runTierA}>Run Tier A batch</button>
    <button disabled={busy} on:click={watchTierB}>▶ Watch Tier B</button>
  </div>
  {#if error}<p class="error">{error}</p>{/if}
</div>
