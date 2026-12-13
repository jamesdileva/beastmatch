# Calibration A↔B — Findings (Sprint 7, 2026-12-12)

Suite: 15 cases (`beastmatch/calibration.py`), seed 42, Tier A n=100/case,
Tier B n=20/case, default profile/stats, Meme Canon preset.
Re-run: `python -m beastmatch calibrate [--quick] [--fit] --out calibration-results.json`
(also available in the UI under the Calibration tab).

## Headline

**10/15 PASS** (|Δwin| ≤ 5pp), mean |Δ| **23.1pp**, max |Δ| 95pp.
The acceptance target (±5pp everywhere) is **not** met; the failures are
structural (below), not parameter-tuning problems. Raw data:
`calibration-results.json`.

| Case | A win% | B win% | Δpp | Dur A→B |
|------|-------:|-------:|----:|--------:|
| lion×4 vs wolf×15 | 5 | 100 | −95 | 56s→42s |
| lion×1 vs rat×500 | 0 | 0 | 0 | 152s→145s |
| gorilla×5 vs wolf×15 | 92 | 100 | −8 | 81s→40s |
| bear×3 vs lion×4 | 3 | 0 | +3 | 68s→**221s** |
| bull×7 vs wolf×15 | 100 | 100 | 0 | 52s→47s |
| gator×10 vs bull×7 | 100 | 100 | 0 | 84s→50s |
| lion×4 vs hawk×50 | 100 | 10 | +90 | 96s→215s |
| rat×500 vs hawk×50 | 100 | 100 | 0 | 34s→**311s** |
| hunter×1 vs lion×4 | 0 | 0 | 0 | 20s→19s |
| hunter×1 vs wolf×15 | 0 | 0 | 0 | 21s→20s |
| gorilla×5 vs rat×1000 | 0 | 0 | 0 | 323s→373s |
| bear×3 vs rat×1000 | 0 | 0 | 0 | 218s→199s |
| meme hawk+rat | 57 | 0 | +57 | 190s→68s |
| meme bull+rat | 93 | 0 | +93 | 132s→30s |
| meme lion+gorilla | 0 | 0 | 0 | 27s→22s |

## Fit search — tried, rejected

Candidates at n=50/case scored against the same Tier B results:

| Params | Mean \|Δ\| | Max \|Δ\| |
|--------|-----------:|----------:|
| baseline `{}` | 23.7pp | 98pp |
| `arrival_spread=0.2` | 24.7pp | 98pp |
| `engagement_efficiency=0.7` | 22.5pp | 98pp |
| `engagement_efficiency=1.3` | 24.5pp | 98pp |
| `target_switch_delay=3s` | 24.4pp | 98pp |
| all combined | 22.4pp | 98pp |

Best improvement is ~5% relative (meme cases only, within noise at n=50)
and nothing moves the four big divergences. **Defaults were not changed**
(no `ENGINE_VERSION` bump; golden seeds unaffected). The knobs remain
available per-scenario for future calibration rounds.

## Post-v1 lever fit — ADOPTED (tier-a-0.3.0)

Three new Tier A levers were added (`screening_factor`,
`aerial_targetability`, `allocation_concentration`) and a second fit
search run (9 candidates, n=50/case scored vs the same Tier B results):

| Params | Mean \|Δ\| | Max \|Δ\| |
|--------|-----------:|----------:|
| baseline (pre-lever defaults) | 23.7pp | 98pp |
| screening 0.5 / 0.8 | 25.7 / 26.5pp | 98–100pp |
| aerial 0.1 / 0.5 | 18.1 / 23.2pp | 98pp |
| allocation γ=0.5 / γ=2.0 | 13.5 / 26.8pp | 98–100pp |
| **γ=0.5 + aerial 0.1** | **7.6pp** | 98pp |

Pre-set adoption criteria (≥15% relative mean improvement, max not worse)
were clearly met by `{allocation_concentration: 0.5,
aerial_targetability: 0.1}` — per-case it fixes lion-vs-hawk (90→2pp)
and both rat-defender meme cases (58/96→0pp). **Adopted as defaults**,
`ENGINE_VERSION` bumped to `tier-a-0.3.0`, golden seed re-pinned.
Screening was rejected: it moves meme cases *away* from Tier B
(defenders intercepting makes Tier A even more optimistic than Tier B).

Post-adoption suite (n=100/20, seed 42, `calibration-results.json`):
**13/15 PASS, mean |Δ| 7.1pp, max 95pp**. Remaining drifts are the
single-cohort pack cases (lion×4 vs wolves −95pp, gorilla×5 vs wolves
−8pp) — allocation levers cannot fix within-cohort focus-fire vs
spatial dispersion. Consequence: under calibrated defaults the meme
solver is flat — all 36 pairs at 0% defender wins, ranked by your
survival time (rat pairs longest, ~29–34s). That matches Tier B on
every sampled meme pair.

## R2 stat updates (post-v1) — spot-check effects

R2 research (see `docs/modeling-guide.md`) changed three values:
lion damage 38→42, wolf damage 14→18 (modeled carnassial forces,
Rozycka 2024), hunter attack_rate 0.4→0.2 (FM 23-10 aimed-fire band).
Spot-check (n=100/20, seed 42) on affected cases:

| Case | Pre-R2 Δ | Post-R2 Δ | Note |
|------|---------:|----------:|------|
| lion×4 vs wolf×15 | −95pp | −90pp (A 0%, B 90%) | B duration 42s→218s: stronger wolves wound lions into long spatial stalemates |
| gorilla×5 vs wolf×15 | −8pp | **−63pp (A 37%, B 100%)** | Wolf damage is pivotal in Tier A 1v1s; +4 damage flipped the case |
| hunter×1 vs lion×4 | 0pp | 0pp | unchanged |
| meme lion+gorilla | 0pp | 0pp | unchanged |

The gorilla/wolf flip is a genuine sensitivity finding, not hidden:
wolf `damage_per_hit` conversion (canine 1141 N vs carnassial 2426 N
basis) is now the top R2b question. Species stats were **not** tuned
back to fit Tier B — calibration knobs exist for that — but the suite
should be re-run in full after any wolf-damage revision.

## Residual divergences (justified exceptions)

1. **lion×4 vs wolf×15 (−95pp).** Tier A lets all 15 wolves apply
   slot-capped focus-fire onto sequential lion victims (ring×2 layers,
   focus-fire front unit), while Tier B separation + per-agent slots +
   first-found targeting spreads wolves across lions and they queue —
   lions sweep-kill wolves faster spatially. → Tier A *target
   allocation* (proportional split, perfect focus) is the weak model.
2. **lion×4 vs hawk×50 (+90pp).** Tier A ground-vs-flyer penalty (×0.25)
   still lets lions kill hawks fast (abstract ring slots per hawk,
   continuous engagement); Tier B hawks are only targetable in the dive
   portion of their cycle and harass for ~215s. → Tier A *aerial
   engagement* model is too generous to ground melee.
3. **meme rat-defender pairs (+57/+93pp).** In Tier B you die at 30–68s
   to arriving hawks/lions while 10k defender rats are still mostly
   alive (survivor fraction 0.95–0.99): rats must physically acquire
   targets within 4 m inside a separating pile, whereas Tier A counts
   thousands of surface contacts instantly. Also amplifies the known
   no-screening simplification. → Tier A *swarm contact throughput* and
   *screening* are the weak models. This is the most important finding:
   Tier A rat-defender win rates are optimistic vs spatial reality.
4. **gorilla×5 vs wolf×15 (−8pp).** Borderline; same focus-spread
   mechanism as (1), smaller magnitude.

Duration-only divergences in PASS cases (bear/lion 68s→221s,
rat/hawk 34s→311s) show Tier B stalemates: low-DPS survivors take far
longer to finish spatially isolated opponents than Tier A's abstract
front arrives. Win-rate parity hides these; duration is a secondary
calibration signal for Sprint 8+ work.

## What this means for trust

- Tier A is trustworthy for **swarm-attacker** and **non-rat meme**
  questions (all PASS, including the 0% floor cases).
- Tier A is **not** trustworthy for: pack-vs-apex focus fire, aerial
  harassment outcomes, or rat-defender meme win rates. The UI drift
  badge flags exactly the suite scenarios; treat other Tier A numbers
  near those regimes as directional only.
- Next calibration levers (not fitted here): a Tier A screening factor
  (defenders intercept before "you"), aerial targetability duty model,
  and target-allocation dispersion. Revisit after Sprint 8 formats.
- **Post-v1 update:** aerial targetability and allocation dispersion
  were fitted and adopted (above); screening was fitted and rejected.
  The remaining structural gap is pack focus-fire vs spatial dispersion
  (lion/gorilla vs wolves), which needs a within-cohort dispersion model,
  not a scalar knob.
