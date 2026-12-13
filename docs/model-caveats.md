# Model Caveats — how Tier A and Tier B decide fights

Mirror of the in-app Info Panel (header "ⓘ Caveats"). Read with
`docs/calibration.md` (measured divergences) and `docs/modeling-guide.md`
(stat conversion assumptions).

## The short version

- Every number is conditional on the stat profile + model + engine
  version. Never quote a win rate without those.
- Tier A = fast cohort arithmetic. Tier B = literal spatial agents.
  Sprint 7 calibrated them: 10/15 suite cases within ±5pp; exceptions
  are documented below and flagged with drift badges in the UI.
- Most stats are modeled placeholders with provenance. Only rat bite,
  gator bite, and hawk mechanics have been through R1 research.

## Tier A (fast engine)

- Animals are cohorts. Attackers reaching the centre split strength
  across targets in proportion to surface area, capped by engagement
  slots: climbers by surface area, ground attackers by ring perimeter,
  fliers by aerial lanes.
- Damage is pooled focus-fire with a targets-per-hit kill cap;
  overflow damage is wasted.
- Arrival time = distance ÷ speed (hawks ~12s, rats ~86s from 300 m).
- No defender screening: attackers at the centre hit "you" by surface
  share.
- Morale/aggression/arrival-spread/fit knobs are explicit assumptions.

## Tier B (arena)

- Individual agents must physically reach targets; melee acquisition is
  within ~4 m, then they chase. Separation makes swarms pile and queue.
- The same engagement slots apply per individual — excess attackers
  wait behind the contact ring doing no damage.
- Hawks are ground-targetable only mid-dive; hunters are range/ammo
  limited.

## Numbers vs strength (the lion/wolf example)

Neither engine is "more numbers win" or "stronger fighter wins":

- Tier B, lions×4 vs wolves×15 → lions win. Only ~14 wolves can contact
  one lion at once; the rest queue. Lions kill up to 2 wolves per hit,
  so the queue feeds them replacements one at a time.
- Tier A, same matchup → wolves win ~95%. All 15 wolves' slot-capped
  strength pools onto the front lion with perfect coordination (no
  travel/queue), burning through lions faster than they can cull wolves.

Fights are decided by **engaged strength** — headcount × per-unit
lethality, capped by contact geometry — over time. Numbers saturate the
cap and then stop helping; quality dominates below the cap and in
front-line replacement speed.

## Known divergences (Sprint 7)

- Rat-defender meme pairs: Tier A 57–93% vs Tier B 0% (you die early
  while defender rats are still queued; Tier A swarm throughput and
  no-screening are the weak models).
- Aerial vs ground apex: Tier A is too generous to ground melee vs
  fliers.
- Pack focus-fire: Tier A concentrates perfectly; Tier B disperses.
- Duration-only divergences exist even where win rates agree
  (spatial stalemates last much longer).

## What v1 ignores

Open flat terrain; unarmed 100-HP human anchor (not a measurement);
no stamina, pack tactics, or screening; Tier A seeds don't map 1:1 to
Tier B runs. Timeouts are reported separately, never counted as wins.
