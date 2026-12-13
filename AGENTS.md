# AGENTS.md — Beastmatch working agreements

Beastmatch is a local, data-driven "who wins?" matchup simulator.
Design docs (read before changing direction):
`architecture.md`, `implementation.md`, `sprint-roadmap.md` (contains a
Status section with actuals vs plan — keep it updated).

## Sprint workflow (every sprint, no exceptions)

1. **Plan + scope** — state the sprint goal, which roadmap checklist items are
   in scope, and what is explicitly out of scope. Update the roadmap Status
   table if the order deviates from `sprint-roadmap.md`.
2. **Implement** — small, tested increments inside the agreed scope.
3. **Verify** — run the full test suite (`python -m pytest -q`). For
   engine/stat changes also re-run the affected CLI spot-checks (single
   pair, solver, or sensitivity) and record the numbers.
4. **Document** — update README (commands/findings) and the roadmap Status
   section in the same commit as the behavior change.
5. **Commit + push** — one commit per sprint milestone (or per logical
   increment), message style below, then `git push`. Never leave a sprint
   uncommitted in the working tree.

## Hard rules

- **Engine boundary:** `beastmatch/` is pure Python (no FastAPI/SQLite/web
  imports). It takes a validated `ScenarioConfig` + resolved species +
  seed and returns results. Web/DB code (when it lands) wraps the engine,
  never the reverse.
- **RNG discipline:** no global RNG. Per-run seeds come from
  `beastmatch/rng.py` (`SeedSequence.spawn` → integer seeds) so sequential
  and future parallel runs reproduce exactly.
- **Engine versioning:** bump `ENGINE_VERSION` in `beastmatch/__init__.py`
  whenever combat rules change, and re-pin the golden-seed test in
  `tests/test_engine.py`. A golden test failure means "rules changed" —
  never silently edit expected values without noting why.
- **Stats provenance:** every value in `data/species/*.yaml` carries
  `source`, `confidence` (low/med/high), and `note`. Never invent citations:
  if a source was not actually read, `source: null` and say "modeled".
  Researched values go in `data/sources.yaml` first, then reference the
  `src_*` id from the YAML stat. Conversion assumptions live in
  `docs/modeling-guide.md`.
- **Results honesty:** all outputs are conditional on stat blocks + model.
  Never present a win rate without its preset/engine version/run count
  when the distinction matters.
- **Tests:** engine changes need tests (rules unit tests, determinism,
  invariants like alive+dead = initial count, monotonicity sanity).

## Current order of work

Step 1 sweeps/sensitivity (done) → R1-lite (done: rat/gator/hawk flagged
stats researched; human HP/screening is a documented modeling decision) →
Sprint 3 process-pool runner (done) → Sprint 1 data layer (done: SQLite/
profiles/API in `backend/`, packaging spike same-machine PASS) →
Sprint 4 frontend (done: Svelte SPA in `frontend/`, scenarios/batches/
SSE/persistence API, packaged build includes UI) → Sprint 5 Tier B
(done headless: `beastmatch/tier_b/`, perf spike PASS ~10.5 ms/step @10k) →
Sprint 6 Live Arena (done: WS streaming + Canvas SPA, render spike PASS) →
Sprint 7 Calibration A↔B (done: 10/15 PASS ±5pp, fit rejected, residual
divergences in `docs/calibration.md`) → Sprint 8 Sweeps/Formats (done:
sweep UI/API, Builder, FFA + allied toggle, caveats Info Panel) →
Sprint 9 Polish & Release (done — **v1.0.0 tagged**). Post-v1: calibration
levers done (`tier-a-0.3.0`, 13/15 PASS); R2 research done (remaining
species sourced; wolf-damage conversion is the top R2b question); roster
expansion done (tiger/elephant/hippo/python/ants, suite 19 cases);
arena interpolation + solver cancellation + casualty bands done.
Post-v1 backlog as scoped is complete — next is future features (TBD)
and bug fixes from usage. Clean-VM test is deferred to the user. See roadmap
Status for detail. Repo:
https://github.com/jamesdileva/beastmatch

## Commands

```powershell
pip install -e .[dev]
python -m pytest -q
python -m beastmatch species
python -m beastmatch run --defenders hawk,rat --n 200 --seed 42
python -m beastmatch solver --n 100 --seed 42 --out solver-results.json
python -m beastmatch sensitivity --defenders hawk,rat --n 100 --seed 42
python -m beastmatch sweep-aggression --defenders hawk,rat --species rat --n 100
python -m beastmatch sweep-count --defender lion --defender-count 4 --attacker rat --n 100
python -m backend --port 8000
npm --prefix frontend run dev        # vite dev server (proxies /api to :8000)
npm --prefix frontend run build      # builds SPA into backend/static (gitignored)
npm --prefix frontend run check      # svelte-check
```

## Commit style

Conventional-ish, imperative, scoped:
`sprint2: tier-a cohort simulator + CLI`, `r1: rat/gator/hawk stats from sources`,
`sprint3: process-pool batch runner`. One logical change per commit.
