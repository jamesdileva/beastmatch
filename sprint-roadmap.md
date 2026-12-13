# Beastmatch — Sprint Roadmap

Companion to `architecture.md` and `implementation.md`.

**Assumption:** a sprint ≈ 1 focused week (or ~2–4 working sessions). Sprints are sized by scope, not calendar, so shift freely.

---

## Overview

| Sprint | Theme | Outcome |
|--------|-------|---------|
| **0** | Spikes & skeleton | Feasibility proven; empty app packages to an exe |
| **R1** | Research: core 9 + "you" | Seed stat blocks with sources & confidence |
| **1** | Data layer | SQLite, seed loading, profiles, species API |
| **2** | Engine core + Tier A | Fast sim running meme scenario from CLI |
| **3** | Monte Carlo + stats API | Batches, Wilson CIs, progress streaming |
| **4** | Frontend shell + Solver v1 | Pick animals → run → see results in browser |
| **5** | Tier B engine | Spatial sim headless, deterministic |
| **6** | Live Arena | Watch runs on animated canvas |
| **7** | Calibration A↔B | Tier A trusted; drift warnings |
| **8** | Sweeps, sensitivity, formats | Aggression sweeps, 1v1/FFA/teams, tornado charts |
| **9** | Polish & release | Hardened package, docs, export, UX pass |
| **R2+** | Roster expansion (parallel) | More animals, better stats |

**First milestone ("answer the meme"):** end of Sprint 4.
**Second milestone ("watch it happen"):** end of Sprint 6.
**Trust milestone:** end of Sprint 7.

---

## Status (2026-12-12) — actuals vs plan

Execution deviated from the suggested order (`0 → R1-lite → 1 → 2 → 3 → 4`):
engine-first leapfrog to answer the meme via CLI before web/DB.

| Sprint | Actual | Notes |
|--------|--------|-------|
| 0 | ~50% | Packaging spike PASS same-machine (`spike-results.md`: PyInstaller onedir exe serves API, seeded from bundled data; clean-VM test owed). Tier B perf + render spikes still owed |
| R1 | R1-lite done | Tornado-flagged stats researched (`docs/modeling-guide.md`, `data/sources.yaml`): rat bite ~57 N modeled (damage band retained), gator damage 45→70 (Erickson 2012 ~7.2 kN @230 kg), hawk p_hit 0.6→0.45 / mass 1.35 kg (Ward 2002, Orde 1977, Goslow 1971). Full R1 for remaining species/stats still owed |
| 1 | **Done** | SQLite/SQLAlchemy + versioned migrations (`backend/`), idempotent seed (never overwrites edits), profiles create/clone/edit/reset/export/import with Default immutable, FastAPI `/species` `/profiles` `/formats` `/presets`, `platformdirs` user DB. 7 API/DB tests |
| 2 | ~85% | Tier A + CLI done (`python -m beastmatch`, scenario YAML supported); golden-seed test added in Step 1 |
| 3 | ~85% | Process-pool runner + API completion done: scenarios/batches/solver jobs persisted (schema v2), SSE progress, cancel/delete, JSON/CSV export (36×1,000 in 96.5s on 12 cores). Still owed: casualty bands (survival histogram is client-side from runs) |
| 4 | **Done (Milestone 1)** | Svelte+TS SPA served by FastAPI: Solver pick-2/run-all-36 + heatmap, batch results w/ assumptions drawer, Species Library edit/clone, batch history. Packaged build includes UI (frozen exe smoke incl. parallel batch PASS) |
| 5 | **Done (headless)** | Tier B spatial engine (`beastmatch/tier_b/`): SoA world, grid index + staggered targeting, slots/shared-rules attacks, hawk dive, hunter ranged, morale, binary frames. Perf spike PASS: ~10.5 ms/step @10,096 agents (budget 30) — grid chosen, no KD-tree/Numba (`spike-results.md`). Determinism + invariants tested |
| 6 | **Done (Milestone 2)** | Live Arena: replay persistence (schema v3), WS streaming of steppable Tier B sessions w/ keyframe seek, Canvas renderer (LOD/camera/follow-you/minimap/HUD/ticker), watch buttons from results, engine-mismatch warning. Render spike PASS: 20k dots 59.6 fps/2.05 ms draw — Canvas 2D, no PixiJS. Frozen-exe WS smoke PASS |
| 7 | **Done (trust milestone, with exceptions)** | 15-case A↔B suite + harness + fit search (`beastmatch/calibration.py`, `calibrate` CLI/`make calibrate`), persisted runs (schema v4), Calibration report page + drift badges. Result: 10/15 PASS ±5pp, mean \|Δ\| 23.1pp; fit candidates rejected (22.4 vs 23.7pp baseline — defaults kept, no engine bump); 4 structural divergences documented in `docs/calibration.md` |
| 8 | **Done** | Sweep engine + UI charts (aggression curves w/ CI, count break-even, tornado), persisted sweep jobs (schema v5); Builder UI for arbitrary teams/1v1/FFA; FFA last-species/last-cohort reporting in both engines; attackers-allied toggle implemented via faction-split builder + config validation; global caveats Info Panel (`docs/model-caveats.md`) explaining Tier A vs Tier B mechanics and the lion/wolf divergence |
| 9 | **Done — v1.0.0** | UX pass (empty states, keyboard shortcuts 1–6/?/Esc/Space, dark/light theme), PNG chart exports + shareable result card, Settings view (data dir/versions via `/api/settings`, persisted run defaults, theme), rotating file logging + unhandled-error handler, About via caveats panel. Version stamped 1.0.0 (engine rules unchanged: `tier-a-0.2.0`). Isolated-copy install smoke PASS (exe copied outside repo, stripped env, settings/schema5/species/index verified); true clean-VM test remains the one pre-distribution check |

**Agreed next order:** Step 1 (done) → R1-lite targeted at tornado-flagged stats
(done: rat/gator/hawk; human HP kept as documented modeling decision) →
Sprint 3 process-pool runner (done) → Sprint 1 data layer (done, incl.
packaging spike same-machine PASS — see `spike-results.md`) →
Sprint 4 frontend + Sprint 3 API completion (done — **Milestone 1 reached**) →
Sprint 5 Tier B headless engine (done; perf spike PASS) →
Sprint 6 Live Arena (done — **Milestone 2 reached**) →
Sprint 7 Calibration A↔B (done — **trust milestone**, 10/15 PASS with
documented structural exceptions; see `docs/calibration.md`) →
Sprint 8 Sweeps/Sensitivity/Formats (done: sweep UI/API, Builder, FFA +
last-species, allied toggle via factions, caveats Info Panel) →
Sprint 9 Polish & Release (done — **v1.0.0 tagged**).

**Post-v1 backlog (priority order):** (1) calibration levers — DONE
post-v1 (`tier-a-0.3.0`: allocation γ=0.5 + aerial 0.1 adopted, mean |Δ|
23.7→7.1pp, 13/15 PASS; screening fitted+rejected; pack focus-fire remains);
(2) R2 research: DONE post-v1 (lion/wolf/bear/gorilla/bull/gator-armor/
hunter re-sourced; lion dmg 42, wolf dmg 18, hunter rate 0.2; wolf-damage
conversion flagged as top R2b question by calibration spot-check);
(3) true clean-VM install test before wider distribution — **deferred to
user** (fresh-PC check; isolated-copy smoke already PASS);
(4) roster expansion R3: DONE post-v1 for land species (tiger, elephant,
hippo, python, army ants — research-first, calibration suite 19 cases,
all 4 new cases PASS; ants Tier-A-only at scale). Orcas/sharks still
deferred pending water terrain;
(5) arena frame interpolation (agent IDs in wire format v2 + buffered
ID-keyed playback), solver-job cancellation, casualty bands — **DONE
post-v1**. Post-v1 backlog as scoped is complete; remaining work is
future features (TBD) and bug fixes from usage. Clean-VM test remains
deferred to the user with a fresh PC.
Repo: https://github.com/jamesdileva/beastmatch — per-sprint workflow in
`AGENTS.md` (plan/scope → implement → verify → document → commit + push).

---

## Sprint 0 — Spikes & Skeleton

**Goal:** kill the biggest unknowns before building on them.

- [ ] Repo scaffold, `pyproject.toml`, ruff/mypy/pytest, Makefile
- [ ] **Packaging spike:** FastAPI + SQLite + static SPA + `ProcessPoolExecutor` → PyInstaller `onedir` → runs on a clean Windows machine
- [ ] **Perf spike (Tier B):** numpy SoA with 10k agents + grid index; measure ms/step
- [ ] **Render spike:** Canvas 2D drawing 10k–20k moving dots from binary frames over WebSocket; measure fps
- [ ] Decide: grid vs `cKDTree`; Canvas vs PixiJS; Numba yes/no
- [ ] Write a short `spike-results.md`

**Definition of done:** a "hello world" exe launches the dashboard, round-trips a DB row, runs a parallel job, and streams a dummy WS frame. Perf numbers recorded and compared to budget (`sim ≤ 30 ms/step`, `≥ 30 fps`).

**Exit decision:** if Tier B misses budget → adjust agent cap, lower tick rate, add LOD, or adopt Numba (if it packages).

---

## Sprint R1 — Research: Core Roster

**Goal:** credible default stat blocks for **hawk, gator, bear, bull, hunter (+rifle), wolf, rat, gorilla, lion, + human "you"**.

- [ ] Define stat checklist (see architecture §6.2) and a **modeling guide** for converting real facts into game stats (e.g. bite force → damage per hit, hide thickness → flat armor)
- [ ] Gather per species: mass, size/footprint, speeds (sprint/sustained), bite/strike data, durability proxies, behavior notes
- [ ] Record each value with **source, confidence, note** in `data/species/*.yaml` + `sources.yaml`
- [ ] Hard-case notes: rat damage vs. thick-hided animals, hawk dive mechanics, hunter rifle assumptions (caliber, mag, reload, accuracy)
- [ ] Flag all `low` confidence stats → feeds sensitivity analysis later

**DoD:** 10 YAML files validate against schema; every stat has a source *or* an explicit "modeled assumption" note; reviewed by you.

*(Can overlap with Sprint 1. Engine work in Sprint 2 can begin on placeholder values.)*

---

## Sprint 1 — Data Layer

- [ ] SQLAlchemy models + migration runner (`schema_version`)
- [ ] Seed loader: YAML → DB (idempotent; never overwrites user edits)
- [ ] Profiles: create, clone, edit stat (with provenance), reset-to-default
- [ ] Pydantic schemas; stat-key enum
- [ ] API: `/species`, `/profiles`, `/formats`, `/presets`
- [ ] User data dir via `platformdirs`; export/import profile JSON
- [ ] Tests: seed idempotence, profile cloning, migration up

**DoD:** `curl /api/species` returns the 10 seeded entities with provenance; editing a stat in a cloned profile doesn't affect Default.

---

## Sprint 2 — Engine Core + Tier A

- [ ] `config.py` (scenario schema + hashing), `rng.py`
- [ ] Rules: damage/armor, engagement slots, overkill, morale, aggression
- [ ] Abilities registry: `melee`, `sweep`, `ranged`, `hit_and_run`
- [ ] Tier A sim loop + win checks (meme + 1v1 first)
- [ ] CLI: `python -m engine.cli run --scenario meme.yaml --n 1000`
- [ ] Unit + property tests; golden-seed regression
- [ ] First sanity pass: 1v1 pairings give plausible orderings; more rats ≥ better for rats

**DoD:** CLI prints win rate for the default meme scenario with one chosen pair; deterministic across runs; < 50 ms/run target measured.

---

## Sprint 3 — Monte Carlo & Stats API

- [ ] Process-pool runner with chunking, progress, cancel
- [ ] Wilson CI, distributions, casualty bands, aggregated `summary_json`
- [ ] API: `/scenarios`, `/batches`, SSE progress
- [ ] `/solver/meme` enumerating all 36 pairs with shared seed base
- [ ] Persist batches/runs; reproducibility check (re-run = identical)
- [ ] Packaging smoke test added to routine

**DoD:** one API call returns ranked results for all 36 pairs in reasonable time (target ≤ 2–3 min for 1,000 runs/pair on a laptop; tune N as needed).

---

## Sprint 4 — Frontend Shell + Solver v1 *(Milestone 1)*

- [ ] Vite + Svelte + TS scaffold, routing, API client, theming
- [ ] Species Library (read-only + basic edit)
- [ ] Meme Solver: pick 2 → run; "Run all 36" → ranking + heatmap
- [ ] Batch results page: win rates + CI, survival histogram, assumptions drawer
- [ ] Aggression + preset controls (Meme Canon / Realistic / Custom)
- [ ] FastAPI serves built SPA; packaged build includes UI

**DoD:** from the packaged app you can answer "how do rats do at 100% aggression vs. each pair of defenders?" with charts. **You can now test your rat hypothesis.**

---

## Sprint 5 — Tier B Engine

- [ ] World SoA, spawn geometry (ring attackers, central defenders + you)
- [ ] Movement: seek + separation + bounds
- [ ] Spatial index + staggered retargeting
- [ ] Slot enforcement + queueing/circling
- [ ] Attacks via shared rules; hawk dive cycle; hunter ranged logic
- [ ] Morale & aggression integrated
- [ ] Headless run + determinism tests + invariants
- [ ] Binary frame encoder

**DoD:** meme scenario (≈10k agents) runs headless to completion within budget; same seed ⇒ identical outcome; invariants pass.

---

## Sprint 6 — Live Arena *(Milestone 2)*

- [ ] WebSocket arena endpoint, play/pause/speed controls
- [ ] Frame decoder + Canvas renderer, color by species, HP tint
- [ ] LOD for swarms, camera pan/zoom, follow-you, minimap
- [ ] HUD: time, side counts, your HP, event ticker
- [ ] Keyframes + seek/scrub
- [ ] "Watch this scenario" button from Results/Solver
- [ ] Replay = seed + config re-sim; `engine_version` mismatch warning

**DoD:** you can watch the 10,000-rat swarm roll over defenders at ≥ 30 fps with usable controls.

---

## Sprint 7 — Calibration A↔B *(Trust milestone)*

- [ ] Calibration suite (~15 scenarios: 1v1s, swarm vs. big, hawk-heavy, mixed meme pairs)
- [ ] Harness: runs both tiers, compares win rate / survival time / casualty curves
- [ ] Fit Tier A parameters (`arrival_spread`, `engagement_efficiency`, `target_switch_delay`)
- [ ] Report page + **drift badge** in Results
- [ ] Document residual disagreements and why

**DoD:** Tier A within ±5 pp of Tier B on the suite (or documented, justified exceptions). Re-run via `make calibrate`.

---

## Sprint 8 — Sweeps, Sensitivity, Formats

- [ ] Sweep engine (1D/2D): aggression, unit counts, hunter ammo, etc.
- [ ] Sweep charts (curves, 2D heatmaps); "how many rats to beat X?" break-even query
- [ ] Sensitivity/tornado analysis on low-confidence stats
- [ ] Formats: 1v1, NvM/teams (2v1, 3v3), Free-for-All (last creature + last species)
- [ ] Builder UI supports arbitrary groups/teams
- [ ] Hostility matrix toggle (attackers allied vs. fighting each other)

**DoD:** you can generate "win rate vs. rat aggression 0→100%" and a tornado chart for the top pair, and run a 3v3 and an FFA.

---

## Sprint 9 — Polish & Release

- [ ] UX pass (empty states, loading, errors, keyboard shortcuts)
- [ ] Export: CSV/JSON/PNG of charts; shareable "result card" image
- [ ] Settings: data dir, run defaults, theme
- [ ] Logging, crash reports to file, "About / assumptions" page
- [ ] Clean-machine install test; version stamping (app + engine)
- [ ] README + quickstart; docs updated

**DoD:** v1.0 tagged; packaged build tested on a clean machine; docs match behavior.

---

## Research Track (parallel / ongoing)

| Phase | Scope |
|-------|-------|
| **R2** | Re-verify `low` confidence stats surfaced by sensitivity (rat damage model, hawk dive, gator armor, hunter hit model) |
| **R3** | Roster expansion: elephants, hippos, tigers, orcas/sharks (needs water terrain), snakes, ants (!), etc. |
| **R4** | Behavior realism: pack tactics, flee/climb behaviors, terrain interactions |

Each new animal = YAML + sources + calibration scenario entry; **no engine changes** unless it needs a new ability.

---

## Backlog / Stretch

- Water & forest terrain (gators/sharks/obstacles)
- Per-unit stamina/fatigue curves in Tier A
- Weapon/gear for "you"
- Tournament mode (round-robin across entire roster)
- Elo-style global ranking across formats
- Optional Electron wrapper (only if native window desired)
- Numba/Cython acceleration if needed
- Video/GIF export of replays

---

## Risk Register

| Risk | Likelihood | Impact | Mitigation | Sprint |
|------|-----------|--------|------------|--------|
| Tier B perf below budget | Med | High | Spike early; LOD; agent cap; Numba | 0 |
| PyInstaller/multiprocessing breakage | Med | High | Package every sprint | 0+ |
| A/B divergence | Med | High | Shared rules core; calibration | 5–7 |
| Questionable stats drive result | High | Med | Provenance, sensitivity, research track | R1/R2/8 |
| Scope creep (roster, terrain) | High | Med | Core 9 first; roster in R3 | all |
| Replay invalidation by rule changes | Med | Low | `engine_version` pinning + warning | 6 |

---

## Suggested Order If Time-Boxed

If you want the answer to your rat hypothesis as fast as possible: **0 → R1 (lite) → 1 → 2 → 3 → 4**. Everything after that is "watch it" and "trust it."
