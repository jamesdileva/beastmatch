<script lang="ts">
  export let open = false;
  export let onClose: () => void;

  function backdropClick(e: MouseEvent) {
    if (e.target === e.currentTarget) onClose();
  }
</script>

{#if open}
  <!-- svelte-ignore a11y-click-events-have-key-events -->
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div class="backdrop" on:click={backdropClick}>
    <aside class="panel" aria-label="Model caveats and guide">
      <div class="panel-head">
        <h2>ⓘ Model caveats &amp; how to read results</h2>
        <button on:click={onClose}>× Close</button>
      </div>

      <section>
        <h3>The short version</h3>
        <ul>
          <li>Every number is <strong>conditional on the stat profile + model + engine version</strong> — never present a win rate without those (they're in each batch's assumptions drawer).</li>
          <li>Tier A (Solver/Batches) is fast cohort arithmetic. Tier B (Arena) is literal spatial agents. They answer the same question with different physics, and Sprint 7 calibrated them: <strong>10/15 suite cases agree within ±5pp</strong>; the exceptions below are known and flagged with drift badges.</li>
          <li>Stats are <strong>modeled placeholders with provenance</strong> (see Species Library confidence colors). Only rat bite, gator bite and hawk mechanics have been through R1 research so far.</li>
        </ul>
      </section>

      <section>
        <h3>How Tier A decides fights (the fast engine)</h3>
        <ul>
          <li>Animals are <strong>cohorts</strong>, not individuals. Each tick, attackers arriving at the centre split their strength across targets by surface area with a dispersion exponent (√ weights — attackers spread attention more evenly than raw size suggests, including onto you), capped by <strong>engagement slots</strong>: climbers pack by surface area (hundreds of rats on one gorilla), ground attackers by ring perimeter (only ~14 wolves around one lion), fliers by aerial lanes.</li>
          <li>Damage is <strong>pooled focus-fire</strong>: hits accumulate on the current front victim, kills are capped at hits × targets-per-hit, and overflow damage is wasted (one lion can't delete 1,000 rats with spillover).</li>
          <li>Attackers <strong>arrive by distance ÷ speed</strong> — hawks in ~12s, rats in ~86s from the standard 300 m ring.</li>
          <li><strong>No screening:</strong> once attackers reach the centre they hit you in proportion to your surface area. Your defenders do not body-block you in Tier A.</li>
          <li>Morale/aggression/arrival-spread are explicit, tunable assumptions (presets + Builder).</li>
        </ul>
      </section>

      <section>
        <h3>How Tier B decides fights (the arena)</h3>
        <ul>
          <li>Every animal is an agent that must <strong>physically reach</strong> its target. Melee agents acquire targets within ~4 m and then chase them; movement includes separation, so swarms pile, queue and jostle instead of overlapping.</li>
          <li>The <strong>same engagement slots</strong> apply per individual: only ~14 wolves can bite one lion at a time; the rest wait behind the contact ring until a front-line wolf dies.</li>
          <li>Hawks are only targetable by ground melee during the dive part of their cycle; hunters shoot from range until ammo runs out.</li>
        </ul>
      </section>

      <section>
        <h3>"More numbers" vs "stronger fighters" — the lion/wolf example</h3>
        <p>Lions ×4 vs wolves ×15 flips between engines (Tier A: wolves ~95% · Tier B: lions 100%). Neither engine is simply counting bodies or raw stats:</p>
        <ul>
          <li><strong>Tier B:</strong> only ~14 wolves can contact each lion at once — the other wolves are queued, dealing no damage. A lion's sweep kills up to 2 wolves per hit, so the queue feeds lions one replacement at a time. Per-engaged-fighter lethality wins over headcount.</li>
          <li><strong>Tier A:</strong> all 15 wolves' slot-capped strength is pooled onto the front lion with perfect coordination (no travel time, no queue). Their combined damage-per-second burns through lions sequentially faster than the lions can cull wolves.</li>
          <li>Rule of thumb: fights are decided by <strong>engaged strength</strong> (headcount × per-unit lethality, capped by contact geometry) over time — numbers saturate the cap, then stop helping; quality matters below the cap and in how fast the front line is replaced.</li>
        </ul>
      </section>

      <section>
        <h3>Known divergences (from Sprint 7 calibration)</h3>
        <ul>
          <li><strong>Rat-defender meme pairs (calibrated post-v1):</strong> originally Tier A said 57–93% vs Tier B 0% (you die early while defender rats are still queued in their own pile). Fitted allocation dispersion brought Tier A to ~0% too — under calibrated defaults every meme pair loses; survival time (rat pairs longest) is what differentiates them.</li>
          <li><strong>Aerial vs ground apex (calibrated post-v1):</strong> a fitted aerial-targetability factor now matches Tier B on lion-vs-hawk (both ~10% defender wins).</li>
          <li><strong>Pack focus-fire (still open):</strong> Tier A concentrates perfectly on the front victim; Tier B disperses spatially (see lions/wolves above). Lions×4 vs wolves×15 remains the largest known divergence (−95pp).</li>
          <li>Post-calibration suite result: <strong>13/15 cases within ±5pp</strong> (mean |Δ| 7.1pp). The Calibration tab has the full table, and batch pages show a drift badge when a scenario matches a suite case.</li>
        </ul>
      </section>

      <section>
        <h3>Reading a result responsibly</h3>
        <ul>
          <li>Check the <strong>confidence interval width</strong> (driven by run count) before comparing two percentages.</li>
          <li>Open the <strong>assumptions drawer</strong>: profile, preset, targeting, engine version, run count, and low-confidence stats in play.</li>
          <li>Sensitivity (Sweeps tab) tells you which assumptions the answer actually depends on — currently rat bite throughput and your HP/screening dominate.</li>
          <li>Watch close calls in the <strong>Live Arena</strong>: if Tier B contradicts Tier A for your scenario, believe the spatial story for that scenario and check the Calibration tab.</li>
          <li>Timeouts are reported separately, never silently counted as wins.</li>
        </ul>
      </section>

      <section>
        <h3>What the model ignores (v1)</h3>
        <ul>
          <li>Terrain is open flat ground (no water for gators, no trees, no climbing escapes).</li>
          <li>"You" are an unarmed human with 100 HP — a scale anchor, not a measurement. Defender screening is the #1 known missing mechanic.</li>
          <li>No stamina/fatigue curves, pack tactics, or per-animal learning; morale is a simple casualty-fraction threshold.</li>
          <li>Tier A seeds do not map 1:1 to Tier B runs — the arena re-simulates the scenario with its own seed.</li>
        </ul>
      </section>
    </aside>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.55);
    z-index: 50;
    display: flex;
    justify-content: flex-end;
  }
  .panel {
    width: min(580px, 92vw);
    height: 100%;
    overflow-y: auto;
    background: var(--panel);
    border-left: 1px solid var(--border);
    padding: 1rem 1.4rem 2rem;
  }
  .panel-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    position: sticky;
    top: 0;
    background: var(--panel);
    padding: 0.4rem 0;
  }
  .panel h2 { font-size: 1.1rem; margin: 0; }
  .panel h3 { color: var(--accent); margin: 1.2rem 0 0.4rem; font-size: 0.98rem; }
  .panel li { margin-bottom: 0.35rem; }
  .panel ul { margin-top: 0.2rem; }
</style>
