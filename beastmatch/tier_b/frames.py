"""Binary frame encoder for the live arena (implementation.md §6).

Wire format: u32 tick | f32 t | u32 n | f32 x[n] | f32 y[n] | u8 species[n]
             | u8 flags[n] | u8 hp_pct[n]
flags: bit0 alive, bit1 can_fly (species), bit2 currently low/diving or
grounded-targetable for fliers. Dead agents are omitted.
"""

from __future__ import annotations

import struct

import numpy as np

from beastmatch.tier_b.world import DEAD, World

HEADER = struct.Struct("<IfI")
FLAG_FLYER = 2
FLAG_LOW = 4


def encode_frame(world: World, tick: int, t: float, *, is_low=None) -> bytes:
    alive = world.state != DEAD
    idx = np.flatnonzero(alive)
    n = len(idx)
    hp_pct = np.clip((100.0 * world.hp[idx] / np.maximum(world.max_hp[idx], 1e-9)), 0, 100).astype(np.uint8)
    flags = np.ones(n, dtype=np.uint8)  # bit0 alive (all included are alive)
    species_arr = world.species_list
    flyer = np.array([bool(species_arr[i].can_fly) for i in world.species_idx[idx]], dtype=bool)
    flags[flyer] |= FLAG_FLYER
    if is_low is not None:
        low = np.asarray(is_low)[idx]
        flags[low] |= FLAG_LOW
    return b"".join(
        [
            HEADER.pack(int(tick), float(t), int(n)),
            world.x[idx].astype(np.float32).tobytes(),
            world.y[idx].astype(np.float32).tobytes(),
            world.species_idx[idx].astype(np.uint8).tobytes(),
            flags.tobytes(),
            hp_pct.tobytes(),
        ]
    )
