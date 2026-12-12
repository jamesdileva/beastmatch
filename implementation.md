# Beastmatch — Implementation Guide

Companion to `architecture.md`. Concrete structure, schemas, algorithms, APIs, and tooling.

Status: **Draft v0.1**. Numbers in examples are **illustrative placeholders**, not researched stats.

---

## 1. Tech Stack

| Layer | Choice | Notes |
|-------|--------|-------|
| Language | Python 3.11+ | |
| Web framework | FastAPI + Uvicorn | REST, SSE, WebSocket |
| Validation | Pydantic v2 | Shared schemas for config/API |
| DB | SQLite via SQLAlchemy 2.0 | Simple versioned migrations (Alembic optional) |
| Numerics | NumPy | SciPy `cKDTree` only if grid index is insufficient |
| Parallelism | `concurrent.futures.ProcessPoolExecutor` | Frozen-safe |
| Frontend | Svelte + TypeScript + Vite | |
| Charts | Apache ECharts | Heatmap, histograms, bands |
| Arena | Canvas 2D | PixiJS/WebGL only if perf demands |
| Packaging | PyInstaller (`onedir`) | Launcher script opens browser |
| Paths | `platformdirs` | DB/logs in user data dir |
| Tests | pytest + hypothesis; Vitest (frontend) | |
| Tooling | ruff, mypy (engine strict), pre-commit | |

---

## 2. Repository Layout

```
beastmatch/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI factory, static mount
│   │   ├── api/                 # routers: species, profiles, scenarios, batches, sweeps, replay
│   │   ├── ws/arena.py          # live arena websocket
│   │   ├── services/            # scenario, batch, sweep, export services
│   │   ├── jobs/runner.py       # process pool, progress, cancel
│   │   └── db/
│   │       ├── models.py        # SQLAlchemy models
│   │       ├── repo.py          # repositories
│   │       ├── migrations/      # versioned SQL/Alembic
│   │       └── seed.py          # load data/*.yaml into DB
│   ├── engine/                  # PURE: no fastapi / sqlalchemy imports
│   │   ├── config.py            # ScenarioConfig, Side, Group, Rules (pydantic)
│   │   ├── rng.py               # SeedSequence helpers
│   │   ├── rules/
│   │   │   ├── damage.py        # armor, per-hit reduction, overkill
│   │   │   ├── morale.py
│   │   │   ├── slots.py         # engagement-slot capacity
│   │   │   └── abilities.py     # registry: melee, ranged, hit_and_run, sweep...
│   │   ├── tier_a/sim.py
│   │   ├── tier_b/
│   │   │   ├── world.py         # SoA arrays
│   │   │   ├── step.py          # movement, targeting, attacks
│   │   │   ├── spatial.py       # grid / KD-tree
│   │   │   └── frames.py        # binary frame encoding
│   │   ├── analysis/
│   │   │   ├── stats.py         # Wilson CI, distributions
│   │   │   ├── sweeps.py
│   │   │   └── sensitivity.py
│   │   └── calibration/harness.py
│   └── data/
│       ├── species/*.yaml       # default stat blocks (with sources)
│       ├── sources.yaml
│       ├── formats/*.yaml       # meme_pick2, ffa, 1v1, teams
│       └── presets/*.yaml       # meme_canon, realistic
├── frontend/
│   └── src/
│       ├── lib/api.ts, lib/ws.ts, lib/stores.ts
│       ├── routes/              # Solver, Builder, Results, Arena, Library, Sweeps, Settings
│       ├── arena/               # renderer.ts, camera.ts, frameDecoder.ts
│       └── charts/
├── packaging/
│   ├── launcher.py
│   └── beastmatch.spec
├── tests/                       # engine, api, golden seeds, calibration
├── docs/                        # architecture.md, implementation.md, sprint-roadmap.md
├── pyproject.toml
└── Makefile                     # dev, test, build-frontend, package
```

---

## 3. Data Formats

### 3.1 Species seed (YAML)

Every value has a provenance triple. Example (placeholder numbers):

```yaml
slug: rat
name: Brown Rat
category: mammal
icon: rat
stats:
  mass_kg:        {value: 0.4,  unit: kg,  source: src_rat_01, confidence: med,  note: "adult brown rat avg"}
  hp:             {value: 6,    unit: hp,  source: null,       confidence: low,  note: "modeled, not measured"}
  flat_armor:     {value: 0,    unit: hp,  source: null,       confidence: med,  note: ""}
  damage_per_hit: {value: 1.0,  unit: hp,  source: src_rat_02, confidence: low,  note: "bite wound severity proxy"}
  attack_rate:    {value: 1.5,  unit: hz,  source: null,       confidence: low,  note: ""}
  reach_m:        {value: 0.05, unit: m,   source: null,       confidence: med,  note: ""}
  speed_sprint:   {value: 3.5,  unit: m/s, source: src_rat_03, confidence: med,  note: ""}
  footprint_m2:   {value: 0.01, unit: m2,  source: null,       confidence: med,  note: ""}
  morale_resolve: {value: 0.3,  unit: 0-1, source: null,       confidence: low,  note: "assumption"}
flags: {can_climb: true, can_fly: false}
abilities: [{type: melee}]
```

### 3.2 Scenario config (engine input)

```yaml
format: meme_pick2
rules:
  win_condition: elimination        # or survive: {seconds: 300}
  time_cap_s: 1800
  attackers_allied: true
  targeting: nearest                # nearest | you_first | weakest
  arena: {size_m: 800, spawn_radius_m: 300, terrain: open}
  preset: meme_canon
sides:
  - name: defenders
    role: defend
    groups: [{species: hunter, count: 1}, {species: lion, count: 4}]
    include_you: true
  - name: attackers
    role: attack
    groups: [{species: hawk, count: 50}, {species: rat, count: 10000}, ...]
overrides:
  aggression: {rat: 1.0}
```

Pydantic models in `engine/config.py` validate and hash this (`config_hash` = SHA-256 of canonical JSON).

---

## 4. Engine Core

### 4.1 RNG discipline

```python
from numpy.random import SeedSequence, default_rng

def run_rngs(base_seed: int, n_runs: int):
    return [default_rng(s) for s in SeedSequence(base_seed).spawn(n_runs)]
```

No global RNG anywhere in `engine/`. `run_seed = (base_seed, run_idx)` is stored for replay.

### 4.2 Shared rules (used by both tiers)

**Per-hit damage after armor:**

```python
def effective_damage(dmg, flat_armor, pct_reduction, min_frac=0.05):
    return np.maximum(dmg * min_frac, dmg - flat_armor) * (1.0 - pct_reduction)
```

`min_frac` prevents total immunity (rat bites on a gator still tickle, but need absurd counts).

**Engagement slots** (`rules/slots.py`):

```python
def contact_slots(target, attacker):
    if attacker.can_climb:     # surface-area packing
        return int(target.surface_area_m2 * attacker.climb_factor / attacker.footprint_m2)
    # ring packing around target
    ring = 2*np.pi*(target.radius_m + attacker.radius_m)
    return int(ring / (2*attacker.radius_m)) * attacker.layers   # layers=1 for most, 2 for small pack animals
```

Fliers use a separate **aerial slot** rule (dive lane capacity) instead of ring packing.

**Overkill / targets per hit:** a single-target attacker kills at most one unit per hit; `sweep` abilities raise `targets_per_hit`. Excess damage vs. a unit's HP is wasted (this is what stops one lion from "deleting" thousands of rats).

**Morale:** each tick compute `casualty_frac`; if `casualty_frac > break_threshold * (1 - resolve)`, the unit switches to `fleeing` (aggression drops to 0; removed from engagement; counts as *incapacitated for win check* only after leaving arena or after `rout_time_s`).

**Aggression:** at spawn, each unit commits with probability `aggression`; non-committed units are `passive` (don't attack, don't count as threat unless attacked). Deterministic via RNG.

### 4.3 Tier A — cohort simulation

State per group: `n_alive`, `hp_pool` (aggregate array or per-unit for N ≤ ~100), `distance_to_front`, `state`.

```python
def tier_a_run(cfg, profile, rng) -> RunResult:
    state = init_cohorts(cfg, profile, rng)
    t = 0.0
    while t < cfg.rules.time_cap_s:
        advance_arrivals(state, dt)                  # distance -= speed*dt (with spread)
        engagements = assign_attackers(state, cfg)   # targeting doctrine → which cohort hits which target
        for e in engagements:
            slots = contact_slots(e.target, e.attacker)
            contacts = min(e.n_attackers, slots_remaining[e.target])
            lam = contacts * e.attacker.attack_rate * dt * e.p_hit
            hits = rng.poisson(lam) if lam < 50 else round(rng.normal(lam, sqrt(lam)))
            dmg = hits * effective_damage(e.attacker.dmg, e.target.armor...) 
            apply_damage(e.target, dmg, hits, rng)   # distributes over HP pool, handles overkill
        apply_morale(state)
        record_timeline(state, t)
        if check_end(state, cfg): break
        t += dt
    return summarize(state, t)
```

Key details:
- `assign_attackers` proportionally splits each attacker cohort's *effective* strength across eligible targets (by doctrine) so rats choose between "you", lions, etc.
- Big defenders vs. swarm: defender hits/sec × `targets_per_hit` = rats killed/sec (capped by rats actually in contact).
- Hawks: effective attack rate multiplied by `dive_duty_cycle = dive_time / (dive_time + recover_time)`; during recovery they are untargetable by ground defenders.
- Hunter: shots/sec limited by `mag_size`/`reload_s`; total shots capped by `ammo`; `p_hit` falls with range/target speed.
- **Fit parameters** (calibrated vs. Tier B): `arrival_spread`, `engagement_efficiency`, `target_switch_delay`.

### 4.4 Tier B — spatial simulation

SoA arrays: `x, y, vx, vy, hp, species, side, state, target, cooldown, stamina, morale, alive`.

```python
def tier_b_step(world, dt, rng):
    if world.tick % RETARGET_EVERY == 0:
        reacquire_targets(world)                    # staggered subset of agents per tick
    steer(world, dt)                                # seek target + separation + wall avoidance
    integrate(world, dt)
    in_reach = find_in_reach(world)                 # spatial index query
    in_reach = enforce_slots(world, in_reach)       # same capacity rule as Tier A, geometric
    resolve_attacks(world, in_reach, rng)           # calls shared rules.damage
    update_abilities(world, dt, rng)                # hawk dive cycle, hunter reload
    apply_morale(world)
    cull_dead(world)
```

Performance notes:
- Spatial index: uniform grid (cell ≈ max reach) first; `cKDTree` per side if grid is awkward.
- Staggered targeting: retarget ~10–20% of agents per tick.
- Avoid Python loops over agents; loops only over *species* or *groups*.
- Frame emission is decoupled from sim step (sim may run faster than render).

### 4.5 Win checks

```python
def check_end(state, cfg):
    you_dead = not state.you.alive
    if cfg.format == "meme_pick2":
        if you_dead:                       return Outcome("attackers_win")
        if attackers_remaining(state)==0:  return Outcome("defenders_win")
        if survive_mode and t >= T:        return Outcome("defenders_win")
    elif cfg.format == "ffa":
        # last creature standing; also record last species standing
        ...
    return None   # timeout handled by caller as Outcome("timeout")
```

### 4.6 Analysis

```python
def wilson(k, n, z=1.96):
    p = k/n; denom = 1 + z*z/n
    center = (p + z*z/(2*n)) / denom
    half = z*sqrt(p*(1-p)/n + z*z/(4*n*n)) / denom
    return center-half, center+half
```

- `sweeps.py`: grid over parameter(s) → one batch per grid point (same seed base for variance reduction).
- `sensitivity.py`: one-at-a-time ±X% perturbation of each stat on top-K decisive stats → tornado data.
- Sanity properties (hypothesis tests): monotonicity in unit counts, aggression=0 ⇒ attackers never win, etc.

---

## 5. Database Schema (SQLite)

```sql
CREATE TABLE sources(id TEXT PRIMARY KEY, title TEXT, url TEXT, citation TEXT, notes TEXT);

CREATE TABLE species(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT, category TEXT,
                     icon TEXT, flags_json TEXT, abilities_json TEXT, is_builtin INT DEFAULT 1);

CREATE TABLE profiles(id INTEGER PRIMARY KEY, name TEXT UNIQUE, parent_id INT NULL,
                      is_default INT DEFAULT 0, created_at TEXT);

CREATE TABLE species_stats(profile_id INT, species_id INT, stat_key TEXT,
                           value REAL, unit TEXT, source_id TEXT NULL,
                           confidence TEXT CHECK(confidence IN ('low','med','high')),
                           note TEXT,
                           PRIMARY KEY(profile_id, species_id, stat_key));

CREATE TABLE scenarios(id INTEGER PRIMARY KEY, name TEXT, format TEXT,
                       config_json TEXT, config_hash TEXT, created_at TEXT);

CREATE TABLE batches(id INTEGER PRIMARY KEY, scenario_id INT, profile_id INT,
                     tier TEXT CHECK(tier IN ('A','B')), n_runs INT, base_seed INT,
                     engine_version TEXT, status TEXT, started_at TEXT, finished_at TEXT,
                     summary_json TEXT);

CREATE TABLE runs(batch_id INT, run_idx INT, outcome TEXT, duration_s REAL,
                  you_survival_s REAL, stats_json TEXT, PRIMARY KEY(batch_id, run_idx));

CREATE TABLE sweeps(id INTEGER PRIMARY KEY, kind TEXT, spec_json TEXT, status TEXT,
                    result_json TEXT, created_at TEXT);

CREATE TABLE replays(id INTEGER PRIMARY KEY, scenario_id INT, profile_id INT,
                     seed INT, engine_version TEXT, config_json TEXT, created_at TEXT);

CREATE TABLE app_meta(key TEXT PRIMARY KEY, value TEXT);
```

- `runs.stats_json` stores compact per-run detail (survivors by species, casualty curve sampled).
- Per-run timelines for 10k-run batches can be large → store **aggregated bands in `summary_json`**, per-run timelines only for first K runs.
- Migrations tracked via `app_meta.schema_version`.

---

## 6. API Specification

### REST (prefix `/api`)

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/species` | List species (with default stats) |
| GET/PUT | `/profiles`, `/profiles/{id}` | List/create/clone/edit profiles |
| PUT | `/profiles/{id}/stats/{species}/{key}` | Edit one stat (with source/confidence/note) |
| GET | `/formats`, `/presets` | Available formats and presets |
| POST | `/scenarios` | Create/save scenario |
| POST | `/batches` | Start batch `{scenario, profile, tier, n_runs, seed}` → `batch_id` |
| GET | `/batches/{id}` | Status + summary |
| DELETE | `/batches/{id}` | Cancel/delete |
| POST | `/solver/meme` | Run all 36 pairs (creates 36 batches) → `solver_id` |
| GET | `/solver/{id}` | Matrix + ranking |
| POST | `/sweeps` | Start sweep `{base_scenario, params, grid}` |
| POST | `/replays` | Create replay handle from scenario+seed |
| GET | `/export/{kind}/{id}` | JSON/CSV export |

### SSE
`GET /api/batches/{id}/events` → `progress`, `partial_summary` (running win rate + CI), `done`, `error`.

### WebSocket — live arena
`/ws/arena/{replay_id}`

Client → server (JSON): `{"op":"play"|"pause"|"speed","value":2.0}` · `{"op":"seek","t":42.0}`
Server → client:
- **Binary frame:** `u32 tick | f32 t | u32 n | f32 x[n] | f32 y[n] | u8 species[n] | u8 flags[n] | u8 hp_pct[n]`
- **JSON events:** `{"t":12.3,"type":"death","species":"hawk"}`, `you_hp`, `side_counts`, `end`

`seek` is implemented via **keyframe snapshots** kept in server memory every ~5 sim-seconds; seek restores nearest keyframe and fast-forwards.

---

## 7. Job Runner

- `ProcessPoolExecutor(max_workers=cpu_count-1)`.
- Batch split into chunks (e.g. 50 runs); each worker receives `(config, profile_data, base_seed, run_idx_range)`.
- Results streamed back; aggregator updates running win rate + Wilson CI; SSE pushes at ~2 Hz.
- Cancellation via shared flag checked between chunks.
- **Frozen-safe:** `multiprocessing.freeze_support()` in launcher; workers import only `engine/` (no app import cycles).

---

## 8. Frontend Implementation

**Stores:** `profile`, `scenarioDraft`, `batchProgress`, `arenaState`.

**Meme Solver view:** 9 species cards → "Run all 36 pairs" → ranking table + 9×9 symmetric heatmap (win rate), click a cell → batch detail → "Watch this" → arena.

**Builder:** format picker, group editor (species + count), preset toggle, aggression sliders (global + per-species), arena/rules panel, run controls (tier, N runs, seed).

**Results:** win-rate bars with CI, survival ECDF, casualty bands, run table, "calibration status" badge, assumptions drawer (profile, preset, low-confidence stats used).

**Arena renderer:**
- `frameDecoder.ts` parses binary frames into typed arrays.
- Render loop: `requestAnimationFrame`; interpolate between last two frames for smoothness.
- Draw: batch by species color (single path per species where possible); LOD: >5k visible agents → 1–2 px points + optional density overlay.
- Camera: pan/zoom, follow-you toggle, minimap.
- HUD: sim time, speed, side counts, event ticker, your HP.

**Species Library:** table with confidence heat (red = low), inline editor, source drawer, "reset to default".

---

## 9. Testing Strategy

| Layer | Tests |
|-------|-------|
| Rules | Unit tests for damage, slots, morale; property tests (monotonicity, bounds) |
| Determinism | Same seed ⇒ identical result (both tiers); golden-seed regression files |
| Tier A | Hand-checkable toy scenarios (1v1 deterministic limits) |
| Tier B | Invariants: no NaN, agents in bounds, counts never increase, slots never exceeded |
| Calibration | Suite of ~15 scenarios, A vs B within tolerance; run in CI nightly / on demand |
| API | FastAPI TestClient; SSE/WS smoke tests |
| Frontend | Vitest for decoders/stores; Playwright smoke (optional) |
| Packaging | Smoke test: built exe starts, serves `/health`, runs a 10-run batch |

---

## 10. Packaging

`packaging/launcher.py`:

```python
import multiprocessing, socket, threading, webbrowser, uvicorn
from app.main import create_app

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

if __name__ == "__main__":
    multiprocessing.freeze_support()
    port = free_port()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="info")
```

PyInstaller notes:
- `onedir`; add `frontend/dist` and `backend/data` as `datas`.
- Seed YAML read via a resource-path helper that handles `sys._MEIPASS`.
- DB path: `platformdirs.user_data_dir("Beastmatch")`.
- Hidden imports for uvicorn/pydantic as needed; test on a **clean machine/VM**.
- Bind to `127.0.0.1` only.

---

## 11. Performance Plan

| Item | Plan |
|------|------|
| Tier A hot path | Vectorize across cohorts; avoid Python per-unit loops |
| Tier B | SoA + grid index; staggered retargeting; preallocated arrays |
| Frame size | Send only alive agents; float32/u8 packing (~10k agents ≈ 110 KB/frame) |
| Rendering | LOD + batched draws; WebGL escape hatch |
| Spike (Sprint 0) | 10k agents numpy sim step time; Canvas draw time; measure before committing |
| Optional | Numba for `step.py` hot loops if spike misses budget **and** packaging proves OK |

---

## 12. Dev Workflow

```
make dev          # uvicorn --reload + vite dev server (proxy /api, /ws)
make test         # pytest + vitest
make calibrate    # run A↔B calibration suite, print report
make build-fe     # vite build
make package      # pyinstaller packaging/beastmatch.spec
```

Conventions: engine package strict typing; every stat key defined once in `engine/config.py` enum; engine version string bumped whenever rules change (invalidates replays/golden seeds intentionally).
