# Spike Results (Sprint 0, partial — 2026-12-12)

## Packaging spike: PASS (same-machine smoke; clean-VM test still owed)

- Build: `pyinstaller packaging/beastmatch.spec --noconfirm` (PyInstaller 6.19.0, Python 3.14.3, Windows) → `dist/beastmatch/beastmatch.exe`, onedir, ~104 MB / 800 files.
- Bundled: `data/species/*.yaml`, `data/sources.yaml`, `backend/static/`.
- Frozen smoke (temp DB via `--db-path`): launcher picked a free port, `GET /health` → `{status: ok, engine_version: tier-a-0.2.0, schema_version: 1}`, `GET /api/species` → 10 seeded species from bundled data, `GET /` → 200 static placeholder.
- Unfrozen launcher (`python packaging/launcher.py`) verified the same way.
- Notes: spec paths anchored via `SPECPATH`; `sys.path` bootstrap needed when running the launcher by path unfrozen. Frozen process-pool batch execution not yet exercised (no batch API until Sprint 3-api/Sprint 4) — `freeze_support()` is wired in launcher and CLI entry.
- **Update (Sprint 4):** rebuilt with the built SPA bundled (`npm --prefix frontend run build` first — `backend/static/` is gitignored build output). Frozen smoke re-verified: `/` serves the SPA, `/api/meme/counts` OK, and a **parallel batch through the frozen exe completed** (`POST /api/batches` n=5 workers=auto → done), proving frozen multiprocessing spawn. Schema now v2.
- **Update (Sprint 9, v1.0.0):** isolated-copy install smoke PASS — exe copied outside the repo to a fresh directory, run with a stripped environment (System32-only PATH, no Python), temp data dir: `/health` OK, `/api/settings` reports app 1.0.0/schema 5 with the isolated DB path, `/` serves the SPA, `/api/species` seeds 10 species from bundled data. This is not a true clean-VM test (same Windows install underneath); do one before wider distribution.
- Still owed: clean-machine/VM install test (Sprint 9).

## Tier B perf spike: DONE (Sprint 5) — uniform grid, no KD-tree, no Numba

Measured with `python -m beastmatch bench-b` (12-core box, 10,096 agents):

| Scenario | Steps | Mean ms/step |
|----------|-------|--------------|
| lion+gorilla defenders (transit + early combat) | 190 to outcome | ~10.3 |
| hawk+rat defenders (worst case: defender swarm melee) | 274 to outcome | ~10.5 |

Budget: ≤30 ms/step → **PASS with ~3× headroom**. Decisions:

- **Spatial index: uniform grid (2 m cells), buckets ordered by (cell, side).**
  The side-bucketed ordering was the key optimization: a naive grid cost
  46 ms/step, and a rat-defender pile cost >1,000 ms/step because targeting
  scanned ~70 own-side rats before any enemy in every cell. Enemy-side
  slices + a coarse-cell acquisition gate + first-found melee targeting +
  20-tick staggered retargeting brought the worst case to ~10.5 ms/step.
- **cKDTree: not needed.** **Numba: not needed** (and avoids packaging risk).
- Movement/separation/attacks are numpy-vectorized; Python loops only over
  retarget subsets and slot-accepted attackers.

Known scaling caveat: timings are for this machine; denser custom scenarios
(multiple 10k swarms per side) will cost more — re-bench before Sprint 6 LOD work.

## Render spike: DONE (Sprint 6) — Canvas 2D sufficient, no PixiJS

Headless Edge (CDP-driven, 1280×720, 20,000 moving species-batched dots):
**59.6 fps, avg draw 2.05 ms, p95 draw 2.80 ms**. Decision: Canvas 2D with
species-batched `fillRect` calls (server frames are cohort-contiguous, so
fillStyle changes are rare), LOD point sizing above 5k agents, HP-tint
second pass. PixiJS/WebGL not needed at meme scale. Caveat: headless Edge
with software rasterization; GPU-backed browsers should be comparable or
better. Revisit only if custom scenarios exceed ~50k agents.
