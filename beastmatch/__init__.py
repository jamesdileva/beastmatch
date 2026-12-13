"""Beastmatch pure engine package.

Hard boundary (architecture.md): this package knows nothing about FastAPI
or SQLite. It takes validated configs + resolved species stats + a seed
and returns results.
"""

__version__ = "1.0.0"
# Bump whenever combat rules change (invalidates replays/golden seeds by design).
# 0.2.0: simultaneous pooled damage per tick + per-contact-class slot pools.
# 0.3.0: calibrated Tier A defaults (allocation_concentration=0.5,
# aerial_targetability=0.1; screening/target-switch levers added, default off).
ENGINE_VERSION = "tier-a-0.3.0"
