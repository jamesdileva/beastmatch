# Beastmatch (Tier A MVP)

Local, data-driven "who wins?" simulator. This milestone is the **pure Tier A
cohort engine + CLI** — no database or web UI yet (see `architecture.md`,
`implementation.md`, `sprint-roadmap.md`).

## Quickstart

```powershell
pip install -e .[dev,server]
python -m backend --port 8000   # API + placeholder page (Sprint 1)
python -m beastmatch species
python -m beastmatch run --defenders rat,hawk --n 200 --seed 42
python -m beastmatch solver --n 100 --seed 42
python -m beastmatch sensitivity --defenders hawk,rat --n 100 --seed 42
python -m beastmatch sweep-aggression --defenders hawk,rat --species rat --n 100
python -m beastmatch sweep-count --defender lion --defender-count 4 --attacker rat --n 100
python -m beastmatch run --scenario examples/meme.yaml --n 100
python -m beastmatch run-b --defenders hawk,rat --seed 42   # Tier B headless battle
python -m beastmatch bench-b --defenders hawk,rat --steps 300
python -m beastmatch calibrate --quick --out calibration-results.json
python -m beastmatch ffa --groups rat=1000,lion=4,wolf=15 --n 100
```

`run` evaluates one meme defender pair (you + 2 groups vs. the other 7).
`solver` evaluates all C(9,2) = 36 pairs and ranks them by defender win rate
(with Wilson 95% CIs).

## Layout

```
beastmatch/        pure engine package (no web/DB imports)
  config.py        pydantic scenario/species schemas + config hashing
  rng.py           SeedSequence discipline (no global RNG)
  species.py       YAML seed loader -> resolved numeric stats
  rules.py         damage, engagement slots, morale, ability resolution
  tier_a.py        cohort Monte Carlo simulator
  analysis.py      Wilson CIs, batch aggregation
  solver.py        meme scenario builder + all-36 enumeration
  sweeps.py        aggression/count sweeps + tornado sensitivity
  runner.py        Sprint 3 process-pool batch runner (chunked, progress, cancel)
  cli.py           command line interface
backend/           FastAPI + SQLite data layer (Sprint 1): models/migrations,
                   seed loader, profile services, /api/* routes, static placeholder
packaging/         launcher.py (free-port + browser) + beastmatch.spec (PyInstaller onedir)
data/species/*.yaml  default stat blocks (placeholder values, provenance-tagged)
tests/             engine unit/property tests
```

## Step 1 findings (sensitivity + sweeps, engine tier-a-0.2.0)

Tornado on hawk+rat (base 68% *pre-R1 stats*, n=100/point, ±50% one-at-a-time;
`sensitivity-hawk-rat.json`):

| Driver | Swing (win-rate pp) |
|---|---|
| rat damage / attack rate / p_hit | 60–62 each (one combined throughput in Tier A) |
| human HP | 51 |
| gator damage | 17 |
| everything else tested | ≤10 (noise-level at n=100) |
| rat HP | **0** — big attackers one-shot rats at any plausible HP |

Sweeps: rat-defender win rate vs rat aggression is 0% at ≤0.25, 18% at 0.5,
51% at 0.75, 68% at 1.0. Rat attackers vs 4 lions break even at roughly
500–700 rats (500 → 36% rat wins; 700 → 100%).

**R1 research priority:** rat bite throughput (damage × rate × hit chance
as one modeling question), human HP/screening semantics, then gator damage.
Rat HP needs no research for Tier A outcomes.

**R1-lite (done, `docs/modeling-guide.md` + `data/sources.yaml`):**
rat damage retained at 1.0 (incisor bite modeled ~57 N, Broyde 2021;
attack rate/p_hit remain modeled — the throughput uncertainty is now
documented, not hidden); gator damage 45 → **70** (Erickson 2012:
5,117 N @142 kg scaling to ~7.2 kN @230 kg, pressures ≫ bone shear);
hawk p_hit 0.6 → **0.45** and mass 1.2 → 1.35 kg (Ward 2002 grip ~72 N;
Orde 1977 strike success is vs small prey; Goslow 1971 shows red-tails
are no 120-mph stoop specialists). Post-R1 solver (n=100, seed 42):
gator+rat #1 at 94%, hawk+rat 68% → 57%. Human HP/screening kept as an
explicit modeling decision + Sprint 7 calibration item.

**Sprint 3 process-pool runner (done):** `--workers N` on run/solver
(0 = auto = CPUs−1; solver uses one pool flattened across all 36 pairs).
Parallel results are bit-identical to sequential (per-run integer seeds;
test-enforced). Measured on this 12-core box: hawk+rat n=100 in 2.1 s
(sequential 5.4 s), full solver n=100 in 9.1 s (sequential 46 s), and
n=1,000/pair (36,000 runs) in 96.5 s — inside the Sprint 3 DoD budget.
Progress prints to stderr; cancellation via `BatchCancelled` (threading
event / Ctrl-C). Still owed from Sprint 3: scenarios/batches API + SSE,
DB persistence, survival ECDF + casualty bands.

**Sprint 1 data layer (done):** `pip install -e .[server,dev]`, then
`python -m backend --port 8000` (or `python packaging/launcher.py`).
SQLite via SQLAlchemy with a versioned migration runner (`app_meta
schema_version`); seed loader is idempotent and never overwrites edits.
Profiles: create/clone copy all stats, the Default profile is immutable
(403 — clone first), per-stat edits carry provenance, reset restores seed
values, export/import round-trips JSON. DB lives in the `platformdirs`
user-data dir (`BEASTMATCH_DB_PATH` overrides). Endpoints: `/health`,
`/api/species` (10 entities with provenance), `/api/profiles` CRUD-ish +
clone/reset/export/import, `/api/formats`, `/api/presets`.

**Packaging spike (PASS, same-machine):** `pyinstaller
packaging/beastmatch.spec` builds a `onedir` exe (~104 MB) that serves
the API seeded from bundled data — see `spike-results.md`. Clean-VM
install test still owed (Sprint 9).

**Sprint 4 frontend + Sprint 3 API completion (done):** scenarios/batches/
solver API with DB persistence (schema v2), background jobs on the process
pool, SSE progress (`/api/batches/{id}/events`, `/api/solver/{id}/events`),
cancel/delete, JSON/CSV export. Svelte+TS SPA (`frontend/`): Meme Solver
(pick 2 → run with SSE progress; run-all-36 → ranking table + clickable
9×9 heatmap), batch results (win-rate CI, survival histogram, assumptions
drawer with low-confidence stats), Species Library (clone/edit/reset with
provenance), batch history. Dev: `npm --prefix frontend run dev` (proxies
`/api` to :8000) alongside `python -m backend`. Production build outputs
to `backend/static/` (gitignored) which FastAPI serves; rebuild the exe
after `npm --prefix frontend run build`. Frozen exe verified end-to-end
including a parallel batch through the packaged app.

**Sprint 5 Tier B engine (done, headless):** spatial agent sim in
`beastmatch/tier_b/` (SoA world, ring/centre spawns, seek+separation,
uniform-grid index with staggered retargeting, engagement-slot attacks via
the shared rules incl. hawk dive cycles and hunter ranged/ammo, morale,
binary frame encoder). `python -m beastmatch run-b --defenders hawk,rat`
runs one battle headless; `bench-b` measures perf — **10,496 agents at
~10.5 ms/step** vs the 30 ms budget (see `spike-results.md` for the
grid-vs-KD-tree/Numba decision). Deterministic per seed; invariants tested.
Not yet wired to the UI — that's Sprint 6 (live arena over WebSocket).

**Sprint 6 Live Arena (done — Milestone 2):** replays are persisted
(schema v3: config + seed + engine version) and streamed from a steppable
server-side Tier B session over `/ws/arena/{id}` — binary frames, stats,
death events, play/pause/speed (0.25–16×), and seek/scrub via keyframe
restore + fast-forward re-simulation. The SPA arena view decodes frames
(`frontend/src/lib/frameDecoder.ts`), renders species-colored Canvas dots
with HP tint, LOD sizing, pan/zoom/follow-you cameras, minimap, HUD
(time, side counts, your HP bar), event ticker, and an engine-mismatch
warning. "Watch in Tier B arena" buttons live on batch results and the
solver (deep-link: `/#arena=<replayId>`). Render spike: 20k dots at
59.6 fps / 2.05 ms avg draw (Canvas 2D chosen, no PixiJS) — see
`spike-results.md`. Frozen exe verified including a live WebSocket arena
session. Known v1 limits: frames render latest-only (no cross-frame
interpolation — dead-agent omission breaks index correspondence; needs
agent IDs in a future frame-format revision); solver jobs aren't
cancellable mid-flight.

**Sprint 7 Calibration A↔B (done — trust milestone, with findings):**
15-case suite in `beastmatch/calibration.py` (`calibrate` CLI, UI
Calibration tab, persisted runs schema v4, drift badges on batch results).
Full run (n=100 A / n=20 B): **10/15 PASS** at ±5pp, mean |Δ| 23.1pp.
Fit search over `arrival_spread`/`engagement_efficiency`/
`target_switch_delay` (new Tier A mechanism, default 0) barely helped
(23.7→22.4pp) so **defaults were kept** and the four structural
divergences are documented exceptions in `docs/calibration.md` —
notably Tier A rat-defender meme win rates run 57–93% above Tier B.
Treat Tier A as trustworthy for swarm-attacker/non-rat questions,
directional for pack-focus, aerial, and rat-defence regimes.

**Post-v1 calibration levers (done, `tier-a-0.3.0`):** fitted
`allocation_concentration=0.5` + `aerial_targetability=0.1` as defaults
(mean |Δ| 23.7→7.6pp in fit scoring; post-adoption suite **13/15 PASS,
mean 7.1pp**) — screening was fitted and rejected. Consequence: the
meme solver is now flat-zero (all 36 pairs 0% defender wins, ranked by
your survival time — rat pairs longest at ~29–34s), matching Tier B on
every sampled meme pair. Remaining divergence: pack focus-fire
(lion×4 vs wolves×15, −95pp). See `docs/calibration.md`.

**Post-v1 R2 research (done):** remaining species re-verified against
measured/modeled literature — carnassial bite forces lion 4567 N /
wolf 2426 N / brown bear 3176 N (Rozycka 2024), measured lioness
incisors 1594 N (2023), gorilla FEA ~1723 N, bull gore mechanism from
clinical literature, alligator osteoderm strength ~65 MPa (Chen 2014),
bolt-action aimed fire 10–15/min (FM 23-10), .308 gel penetration
16.5–18.3″. Values changed: lion damage 38→42, wolf 14→18, hunter
attack_rate 0.4→0.2; the rest gained provenance at retained values.
Spot-check flagged wolf damage as pivotal in Tier A 1v1s
(gorilla-vs-wolf flipped 92%→37%) — documented in
`docs/calibration.md` as the top R2b question.

**Post-v1 roster expansion (done):** tiger, African elephant,
hippopotamus, reticulated python, and army ants (*Eciton*) added
research-first (sources in `data/sources.yaml`, conversion notes in
`docs/modeling-guide.md`). Available in Builder/1v1/FFA/Sweeps and the
Species Library (roster now 15); the canonical meme Solver stays the
core 9. Calibration suite grew to 19 cases — all four new cases PASS
(elephant vs lions 81% Tier A vs 80% Tier B). Ants are Tier-A-only at
realistic counts (100k agents; colony advance ~20 m/h means they need
small spawn radii). Orcas/sharks remain deferred pending water
terrain. The clean-VM install test is deferred to the user (fresh-PC
check); isolated-copy smoke already passes.

**Post-v1 backlog item 5 (done):** arena frame format v2 carries stable
u32 agent IDs and the SPA now plays back through a buffered,
ID-keyed interpolation queue (smooth motion across death-induced index
shifts, correct under pause/speed/seek); solver jobs are cancellable
(engine `cancel_event` → job manager → `POST /api/solver/{id}/cancel` →
UI button); batch summaries carry **casualty bands** (mean alive by side
over time from recorded timelines, charted in batch results with PNG
export). That completes the post-v1 backlog as scoped — remaining work
is future features (TBD) and bug fixes from real usage.

**Sprint 8 Sweeps/Formats/Caveats (done):** the attackers-allied toggle now
works (builder splits attackers into per-species factions; configs that
claim unallied attackers in one side are rejected), FFA format reports
last species/cohort in both engines (`python -m beastmatch ffa --groups
rat=1000,lion=4,wolf=15`), and a Scenario Builder supports arbitrary
teams/1v1/FFA. Sweeps run as persisted background jobs (schema v5) with a
UI tab: aggression curves (with CI), count break-even, and the tornado
chart. A global **ⓘ Caveats panel** (also `docs/model-caveats.md`) explains
how each engine decides fights — including why lions×4 beat wolves×15 in
Tier B (queueing caps engaged strength; sweep kills feed one wolf at a
time) but lose in Tier A (perfect pooled focus-fire) — and how to read
every result responsibly.

**Sprint 9 Polish & Release — v1.0.0:** dark/light theme (header toggle,
persisted), keyboard shortcuts (`1`–`6` views, `?` caveats, `Esc`, `Space`
play/pause in arena), Settings view (data dir, DB/log paths and versions
from `GET /api/settings`; persisted run defaults used by Solver/Builder),
rotating file logging at `<data_dir>/logs/beastmatch.log` with an
unhandled-error handler, PNG export for survival/heatmap charts and a
shareable result-card PNG from batch results. Packaged build:
`npm --prefix frontend run build` then
`python -m PyInstaller packaging/beastmatch.spec` →
`dist/beastmatch/beastmatch.exe` (verified from an isolated copy outside
the repo with a stripped environment; a true clean-VM test is still
recommended before wider distribution — see `spike-results.md`).

## Model notes (v0.1 simplifications)

- Results are **conditional on the stat blocks and model**, not biological truth.
  Every species YAML stat carries `source`, `confidence`, and a `note`.
- Defenders stand at the arena centre; attackers spawn in a ring at
  `spawn_radius_m` and arrive by distance ÷ speed (with per-cohort spread).
- Engagement is capped by contact slots (ring packing, surface-area packing
  for climbers, aerial lanes for fliers) — see `beastmatch/rules.py`.
  Slot occupancy is tracked per contact class (climb / ring / aerial pools
  are separate resources), and each tick's damage is pooled per target and
  applied simultaneously, so cohort listing order grants no advantage.
- Attackers who reach the centre contact the whole defender cluster
  (including you) in proportion to surface area — defenders do **not**
  screen/body-block you in Tier A v1. Expect this to be a major
  calibration item against Tier B.
- Damage uses per-hit armor (`effective_damage`) plus a targets-per-hit cap,
  so one lion cannot "delete" thousands of rats with overflow damage.
- Presets: `meme_canon` (aggression 1.0, morale off) and `realistic`
  (aggression < 1, morale on). Morale threshold in this MVP:
  `break_threshold * (0.25 + 0.75 * resolve)` — a deliberately saner
  monotonic form than the literal sketch in `implementation.md` §4.2.
