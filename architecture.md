# Beastmatch — Architecture

> Working title. A local, data-driven "who wins?" simulator: fast Monte Carlo for answers, a live 2D arena for watching them happen.

Status: **Draft v0.1** · Owner: you · Companion docs: `implementation.md`, `sprint-roadmap.md`

---

## 1. Purpose & Goals

Turn meme-style questions ("pick 2 animals to defend you, the rest are coming to kill you") into **reproducible, data-backed answers**.

| # | Goal |
|---|------|
| G1 | Answer matchup questions with **win rates + confidence intervals** from thousands of simulated runs |
| G2 | Let you **watch** any single run as a live animated 2D arena |
| G3 | Make every assumption **visible and tunable** (stats, aggression, morale, arena) |
| G4 | Ship as a **local-only** app: web dashboard + SQLite, bundled with PyInstaller |
| G5 | Be **meme-specific first** but data-driven so new animals/formats are data, not code |

### Non-goals (v1)
- Online/multi-user hosting, accounts, cloud sync
- Photorealistic rendering, 3D
- Claiming biological ground truth (results are *conditional on the stat blocks and model*; see §10)
- Electron (a local browser tab is sufficient; revisit only if native windowing is wanted)

---

## 2. The Meme Scenario (reference case)

Nine animal groups, each with a multiplier:

| Hawk | Gator | Bear | Bull | Hunter | Wolf | Rat | Gorilla | Lion |
|------|-------|------|------|--------|------|-----|---------|------|
| ×50 | ×10 | ×3 | ×7 | ×1 | ×15 | ×10,000 | ×5 | ×4 |

You pick **2 groups** to defend you; the **other 7 attack you**. With 9 groups there are **C(9,2) = 36** distinct defender pairs — the simulator can evaluate **all 36** and rank them. That "Meme Solver" is the headline feature.

Hypothesis to test: *10,000 rats at 100% aggression overwhelm everything.* Likely challenger: hawks (50 aerial units, mobile, hit-and-run).

---

## 3. Glossary

- **Group / Cohort** — N units of one species acting together (e.g. 50 hawks).
- **Side** — a set of groups with a shared objective.
- **Format** — a scenario template (1v1, Meme Pick-2, NvM, Free-for-All).
- **Profile** — a named set of stat values (e.g. `Default v1`, `My Tweaks`).
- **Tier A** — fast statistical engine (no space, cohort-level).
- **Tier B** — spatial agent-based engine (2D, per-animal agents).
- **Batch** — N Monte Carlo runs of one scenario with deterministic seeds.
- **Engagement slots** — physical cap on how many attackers can contact one target at once (the key "swarm" constraint).

---

## 4. System Overview

```
┌────────────────────────────── Local machine ──────────────────────────────┐
│                                                                            │
│  Browser tab  (Svelte + TS SPA)                                            │
│  ┌───────────┬──────────────┬──────────────┬─────────────┬──────────────┐  │
│  │ Meme      │ Scenario     │ Batch        │ Live Arena  │ Species      │  │
│  │ Solver    │ Builder      │ Results      │ (Canvas)    │ Library      │  │
│  └───────────┴──────────────┴──────────────┴─────────────┴──────────────┘  │
│        │ REST (JSON)            │ SSE (progress)        │ WebSocket (frames)│
│  ┌─────▼────────────────────────▼───────────────────────▼────────────────┐ │
│  │ FastAPI app  (single process, launched by PyInstaller launcher)       │ │
│  │  ├─ API layer (routers, pydantic schemas)                             │ │
│  │  ├─ Services (scenario, batch, sweep, replay, export)                 │ │
│  │  ├─ Job runner ──► ProcessPool workers ──► Engine (Tier A / Tier B)   │ │
│  │  └─ Repository layer (SQLAlchemy) ──► SQLite (user data dir)          │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
│                                                                            │
│  engine/  = pure Python package, ZERO web/DB imports (testable alone)      │
└────────────────────────────────────────────────────────────────────────────┘
```

**Hard boundary:** `engine/` knows nothing about FastAPI or SQLite. It takes a validated `ScenarioConfig` + `ProfileData` + seed and returns results/frames. This keeps the sim testable, reusable, and fast.

---

## 5. Components

| Component | Responsibility |
|-----------|----------------|
| **Engine core** | Config schema, units, RNG discipline, **shared combat rules** (damage, armor, morale, abilities) |
| **Tier A engine** | Cohort-level stochastic sim, ~tens of ms per run |
| **Tier B engine** | Spatial agent sim (numpy-vectorized), streams frames, supports replay |
| **Analysis** | Win-rate stats (Wilson CIs), survival-time distributions, casualty curves, sweeps, sensitivity |
| **Job runner** | Parallel Monte Carlo via process pool, progress reporting, cancellation |
| **Repository** | SQLite persistence, migrations, seed-data loading |
| **API** | REST for CRUD/queries, SSE for batch progress, WS for live arena |
| **Frontend** | Dashboard, builder, charts, canvas arena, species editor |
| **Launcher/Packaging** | Picks free port, opens browser, user-data dir, PyInstaller spec |

---

## 6. Simulation Model

### 6.1 Principle: one rules core, two fidelities

Both engines call the **same combat-resolution functions** (damage, armor, abilities, morale). They differ only in *how units find and reach each other*. This is what makes Tier A answers trustworthy: Tier A is **calibrated against Tier B** (§6.5).

### 6.2 Species stat model (data-driven)

Each species is a bag of numeric stats + traits. Every stat carries **source, confidence, and an assumption note** (§8).

| Category | Stats |
|----------|-------|
| Body | mass, radius/footprint, surface area, height |
| Durability | HP, flat armor (per-hit reduction), % damage reduction, pain/morale resolve |
| Offense | damage per hit, attack rate, reach, attack type (bite/claw/gore/ranged/dive) |
| Mobility | sprint speed, sustained speed, stamina, flying flag, climb flag |
| Behavior | aggression (0–1), morale break threshold, targeting priority, group coordination |
| Special | ability list (data-driven, see below) |

**Abilities** are small reusable effects, not bespoke code per animal:

`melee` · `ranged(ammo, reload, accuracy_falloff)` · `hit_and_run(dive, recover)` · `sweep(targets_per_hit)` · `grapple` · `flee_on_morale`

New animals = new data rows composed from existing abilities.

### 6.3 Tier A — Statistical / cohort engine (fast)

- Time-stepped (e.g. dt = 0.25 s), **no spatial layout**.
- Each group = cohort with `count`, per-unit HP pool (aggregate for swarms, individual HP for small-N big animals).
- **Arrival model:** distance ÷ speed with spread, so fast species hit first and rats arrive as a wave (not instantly).
- **Engagement slots:** attackers on a target are capped by the target's contact capacity:
  - ring-packing for non-climbers (`perimeter / attacker_width`)
  - surface-area packing for climbers (rats on a gorilla)
- **Hits:** per tick, expected hits = contacts × attack_rate × dt × p_hit → sampled (Poisson / normal approx), damage reduced by flat + % armor.
- **Overkill & target limits:** a gorilla swatting one rat per strike kills ≤ `targets_per_hit` per strike — defenders can't "delete" 10,000 rats instantly.
- **Targeting doctrine:** how attackers split attention between *you* and *defenders* (nearest-first, you-first, weakest-first).
- Output per run: winner, time-to-outcome, survivors by species, your survival time, casualty timeline.

### 6.4 Tier B — Spatial agent-based engine (watchable)

- Every animal is an agent (position, velocity, HP, state, cooldowns, stamina, morale).
- Fixed timestep (e.g. 0.1 s), numpy struct-of-arrays, spatial index for nearest-enemy queries.
- Steering = seek target + separation (so swarms *physically* pile up and queue).
- Same engagement-slot rule enforced geometrically; excess attackers circle/queue.
- Hawks: dive → pass → recover cycle with altitude flag (ground defenders may be unable to retaliate mid-recovery).
- Hunter: ranged with ammo/reload; accuracy falls with range and target speed.
- Fully **deterministic given seed** → replays are re-simulations, not stored video.

### 6.5 Calibration (A ↔ B parity)

A **calibration harness** runs a library of scenarios through both tiers and compares win rate, survival time, and casualty curves. Tier A has a few explicit fit parameters (arrival spread, engagement efficiency). Acceptance target: **Tier A win-rate within ±5 percentage points of Tier B** on the calibration suite. When they diverge, the dashboard shows a "calibration drift" warning.

### 6.6 Aggression & morale

- **Aggression (0–1):** fraction of a group that commits to attacking; the rest hold back or flee. Global default + per-species override.
- **Morale:** a group breaks when casualty fraction exceeds a threshold scaled by resolve.
- **Presets:**
  - **Meme Canon** — all aggression = 1.0, morale disabled ("they're all coming to kill you").
  - **Realistic** — aggression < 1 for most, morale enabled.
  - **Custom** — whatever you set.

---

## 7. Scenario Formats

All formats compile to one generic structure: **sides → groups → (species, count)**, plus rules.

| Format | Description |
|--------|-------------|
| **Meme Pick-2** | You + 2 chosen groups vs. all other groups. Attackers target *you/defenders*. Solver mode enumerates all 36 pairs |
| **Free-for-All** | Everyone hostile to everyone; winner = last creature or last species standing |
| **1v1** | One group vs. one group (counts adjustable, so 1 lion vs 1 wolf or 4 lions vs 15 wolves) |
| **NvM / Teams** | Arbitrary teams (2v1, 3v3, …) with custom counts |

Rules block (all formats):

- **Win condition:** `elimination` (last side/creature/species standing) · optional `survive(T)` for Meme mode
- **Hostility matrix:** default for Meme = attackers are allied with each other; toggle to "attackers also fight each other"
- **Arena:** size, spawn geometry (attackers ring at radius R, defenders + you at center), terrain (open field v1; water/forest later)
- **Time cap:** hard stop (default 30 sim-minutes) → outcome `timeout`, reported separately (not silently counted as a win)

"You" is an entity with human stats, unarmed by default, defended by your picks.

---

## 8. Data Architecture

SQLite database in the per-user data directory (not inside the PyInstaller bundle).

```
sources ──┐
          ├─< species_stats >── profiles
species ──┘          (profile_id, species_id, stat_key, value, unit,
                      source_id, confidence, assumption_note)

scenarios ──< batches ──< runs
    │            └── summary_json (win rates, CIs, distributions)
    └──< sweeps (kind, param_grid, batch ids)

replays (config_json, seed, engine_version)   # re-simulated on demand
app_meta (schema_version, engine_version)
```

Key design choices:

- **Profiles** let you keep `Default v1` pristine and branch `My Tweaks`. Defaults ship as seed YAML, loaded into SQLite on first run; user edits never mutate defaults.
- **Provenance per stat:** `source_id`, `confidence` (low/med/high), `assumption_note`. The UI surfaces low-confidence stats so the research sprints know where to focus.
- **Reproducibility key:** `(config_hash, profile_hash, engine_version, seed)` fully determines a run.
- **Export/import** profiles and batch results as JSON/CSV.

---

## 9. Analysis & Outputs

- Win rate per side/species with **Wilson 95% CI**
- **Pair matrix/heatmap + ranking** (Meme Solver, all 36 pairs)
- Survival-time distribution for "you" (histogram + ECDF)
- Casualty timelines (mean ± band) per species
- **Sweeps:** vary one or two parameters (aggression 0→1, rat count 100→20,000, hunter ammo) → curves
- **Sensitivity / tornado:** which stats most move the result — answers "how much do we trust this?"
- "Break-even" queries: *how many rats are needed to beat X?*

---

## 10. Validity & Honesty

"Definitive" here means **definitive given the model and inputs**, not real-world truth. The app should make that explicit:

- Every result page lists the profile, preset, engine version, and run count.
- Low-confidence stats flagged; sensitivity analysis shows which assumptions the answer depends on.
- Sanity tests (e.g. adding rats never *hurts* the rat side) guard against model bugs.
- Calibration status shown alongside Tier A results.

---

## 11. Frontend / UX

- **Stack:** Svelte + TypeScript + Vite; charts via ECharts; arena via Canvas 2D (WebGL/PixiJS only if 10k+ agents drop below 30 fps).
- **Views:** Meme Solver · Scenario Builder · Batch Results · Live Arena · Species Library/Editor · Sweeps · Settings/Data
- **Live Arena:** pan/zoom, species color-coding, hp tinting, speed control (0.25×–16×), pause, scrub (via keyframes), event ticker (deaths, kills, "you" HP), "run this seed" from any Tier A outlier.
- **Rendering for scale:** above a density threshold, rats render as 1–2 px dots; optional heat/density overlay.
- **Flow:** run a Tier A batch → see win rate → click an interesting seed → watch it in Tier B.

*(Note: Tier A seeds don't map 1:1 to Tier B runs; the "watch it" button launches a Tier B run of the same scenario, optionally with a chosen Tier B seed.)*

---

## 12. Runtime & Packaging

- **Run mode:** one FastAPI process serves built SPA static files + API. Launcher picks a free port, starts server, opens default browser.
- **PyInstaller:** `onedir` build (faster startup than `onefile`); frontend `dist/` bundled as data; SQLite + logs in `platformdirs` user data dir.
- **Multiprocessing:** requires `freeze_support()` and a frozen-safe worker setup.
- **Dependencies kept lean:** numpy (required), scipy only if needed for spatial queries; Numba is **optional/spiked**, not assumed (bundling risk).
- **No network required** at runtime.

---

## 13. Quality Attributes

| Attribute | Approach / Target |
|-----------|-------------------|
| Determinism | `numpy.random.Generator` + `SeedSequence.spawn`; no global RNG |
| Tier A speed | Meme scenario < 50 ms/run; 1,000 runs < ~30 s on a mid laptop (parallel) |
| Tier B speed | 10k+ agents, sim step ≤ ~30 ms, UI ≥ 30 fps *(targets to verify in Sprint 0 spike)* |
| Testability | Engine unit/property tests; golden-seed regression tests |
| Portability | Windows first; macOS/Linux builds if desired |
| Extensibility | New species/formats/abilities are data + small registered functions |

---

## 14. Decision Log

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | Python + FastAPI backend | Scientific stack, easy packaging, matches your usual suite |
| D2 | Engine isolated from web/DB | Testability, speed, reuse |
| D3 | Hybrid Tier A/B with shared rules core | Fast answers + watchable runs, kept consistent via calibration |
| D4 | Svelte + TS + Canvas 2D | Small bundle, fast, simple to package; upgrade to WebGL only if needed |
| D5 | Web dashboard + PyInstaller, no Electron | Simpler; revisit if native window wanted |
| D6 | SQLite + SQLAlchemy 2.0, in user-data dir | Local, zero-config, upgrade-safe |
| D7 | Replays via deterministic re-simulation | Tiny storage; requires pinned `engine_version` |
| D8 | Species/formats as seed YAML → DB | Data-driven extensibility |
| D9 | Numpy-first; Numba optional | Avoid PyInstaller pain unless perf demands it |

---

## 15. Assumptions to Confirm

These are defaults I chose; tell me if any are wrong.

| ID | Assumption | Default |
|----|------------|---------|
| A1 | Defenders come with their **full meme multiplier** (pick Rats = 10,000 rats defending you) | Yes |
| A2 | Attackers are **allied with each other** in Meme mode (don't fight each other) | Yes (toggleable) |
| A3 | "You" is an **unarmed human** with stats, spawned at arena center with defenders | Yes |
| A4 | Attackers **spawn in a ring** at a fixed distance (default ~300 m), not already adjacent | Yes |
| A5 | Hunter attacking = **rifle with limited ammo**; as a defender, same stats | Yes |
| A6 | Win in Meme mode = **all attackers dead/incapacitated with you alive**; "you die" = loss | Yes |
| A7 | Free-for-all reports both **last creature** and **last species** standing | Yes |
| A8 | Time cap 30 sim-min; timeouts reported separately | Yes |
| A9 | Open flat terrain for v1 (gators not water-bound) | Yes |
| A10 | Default aggression = 1.0 for all in *Meme Canon* preset | Yes |

---

## 16. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Tier B too slow at 10k+ agents in numpy | Laggy arena | Sprint 0 perf spike; spatial grid; LOD rendering; Numba fallback |
| Tier A / B disagree | Loss of trust in fast answers | Calibration harness + drift warning |
| Stat blocks are shaky (e.g. rat bite damage vs. gorilla) | Garbage-in/out | Provenance + confidence + sensitivity analysis + research sprints |
| PyInstaller + multiprocessing + scipy/numba quirks | Broken build late | **Package a skeleton in Sprint 0**, keep building it every sprint |
| Scope creep into huge roster | Delays core | Core 9 + "you" first; roster expansion is a separate research track |
