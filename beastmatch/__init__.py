"""Beastmatch pure engine package.

Hard boundary (architecture.md): this package knows nothing about FastAPI
or SQLite. It takes validated configs + resolved species stats + a seed
and returns results.
"""

__version__ = "0.2.0"
# Bump whenever combat rules change (invalidates replays/golden seeds by design).
# 0.2.0: simultaneous pooled damage per tick + per-contact-class slot pools.
ENGINE_VERSION = "tier-a-0.2.0"
