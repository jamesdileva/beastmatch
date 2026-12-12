# Spike Results (Sprint 0, partial — 2026-12-12)

## Packaging spike: PASS (same-machine smoke; clean-VM test still owed)

- Build: `pyinstaller packaging/beastmatch.spec --noconfirm` (PyInstaller 6.19.0, Python 3.14.3, Windows) → `dist/beastmatch/beastmatch.exe`, onedir, ~104 MB / 800 files.
- Bundled: `data/species/*.yaml`, `data/sources.yaml`, `backend/static/`.
- Frozen smoke (temp DB via `--db-path`): launcher picked a free port, `GET /health` → `{status: ok, engine_version: tier-a-0.2.0, schema_version: 1}`, `GET /api/species` → 10 seeded species from bundled data, `GET /` → 200 static placeholder.
- Unfrozen launcher (`python packaging/launcher.py`) verified the same way.
- Notes: spec paths anchored via `SPECPATH`; `sys.path` bootstrap needed when running the launcher by path unfrozen. Frozen process-pool batch execution not yet exercised (no batch API until Sprint 3-api/Sprint 4) — `freeze_support()` is wired in launcher and CLI entry.
- **Update (Sprint 4):** rebuilt with the built SPA bundled (`npm --prefix frontend run build` first — `backend/static/` is gitignored build output). Frozen smoke re-verified: `/` serves the SPA, `/api/meme/counts` OK, and a **parallel batch through the frozen exe completed** (`POST /api/batches` n=5 workers=auto → done), proving frozen multiprocessing spawn. Schema now v2.
- Still owed: clean-machine/VM install test (Sprint 9).

## Tier B perf spike: NOT DONE

Numpy SoA 10k-agent step timing unmeasured. Budget remains sim ≤30 ms/step, ≥30 fps render. Decide at Sprint 5 kickoff (grid vs cKDTree, Canvas vs PixiJS, Numba yes/no) — no decisions taken yet.

## Render spike: NOT DONE

Canvas 2D 10k–20k dots over WebSocket unmeasured; canvas-vs-WebGL decision deferred to Sprint 5/6 spike.
