/** Decoder for the Tier B binary frame format v2 (beastmatch/tier_b/frames.py).
 *
 * Wire: u32 tick | f32 t | u32 n | f32 x[n] | f32 y[n] | u8 species[n]
 *       | u8 flags[n] | u8 hp_pct[n] | u32 ids[n]
 * flags: bit0 alive, bit1 can_fly (species), bit2 low/targetable.
 * ids: stable agent identity for cross-frame interpolation.
 */

export interface ArenaFrame {
  tick: number;
  t: number;
  n: number;
  x: Float32Array;
  y: Float32Array;
  species: Uint8Array;
  flags: Uint8Array;
  hp: Uint8Array;
  ids: Uint32Array;
}

const HEADER_BYTES = 12;

export function decodeFrame(buffer: ArrayBuffer): ArenaFrame {
  const view = new DataView(buffer);
  const tick = view.getUint32(0, true);
  const t = view.getFloat32(4, true);
  const n = view.getUint32(8, true);
  let off = HEADER_BYTES;
  const x = new Float32Array(buffer, off, n).slice();
  off += n * 4;
  const y = new Float32Array(buffer, off, n).slice();
  off += n * 4;
  const species = new Uint8Array(buffer, off, n).slice();
  off += n;
  const flags = new Uint8Array(buffer, off, n).slice();
  off += n;
  const hp = new Uint8Array(buffer, off, n).slice();
  off += n;
  const ids = new Uint32Array(buffer, off, n).slice();
  return { tick, t, n, x, y, species, flags, hp, ids };
}

export const FLAG_FLYER = 2;
export const FLAG_LOW = 4;
