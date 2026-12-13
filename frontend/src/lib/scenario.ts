/** Scenario config builders mirroring beastmatch/solver.py (Sprint 8). */

export interface MemeOptions {
  preset?: string;
  targeting?: string;
  aggressionOverrides?: Record<string, number>;
  attackersAllied?: boolean;
  spawnRadiusM?: number;
  timeCapS?: number;
}

export function buildMemeConfig(
  speciesOrder: string[],
  counts: Record<string, number>,
  pair: string[],
  opts: MemeOptions = {},
): any {
  const allied = opts.attackersAllied ?? true;
  const attackers = speciesOrder.filter((s) => !pair.includes(s));
  const defenderSide = {
    name: "defenders",
    role: "defend",
    include_you: true,
    groups: pair.map((s) => ({ species: s, count: counts[s] })),
  };
  const attackerSides = allied
    ? [
        {
          name: "attackers",
          role: "attack",
          include_you: false,
          groups: attackers.map((s) => ({ species: s, count: counts[s] })),
        },
      ]
    : attackers.map((s) => ({
        name: `attackers:${s}`,
        role: "attack",
        include_you: false,
        groups: [{ species: s, count: counts[s] }],
      }));
  return {
    format: "meme_pick2",
    rules: {
      win_condition: "elimination",
      time_cap_s: opts.timeCapS ?? 1800,
      attackers_allied: allied,
      targeting: opts.targeting ?? "nearest",
      arena: { size_m: 800, spawn_radius_m: opts.spawnRadiusM ?? 300, terrain: "open" },
      preset: opts.preset ?? "meme_canon",
      aggression_global: null,
      aggression_overrides: opts.aggressionOverrides ?? {},
      morale_break_threshold: 0.5,
      arrival_spread: 0.1,
      engagement_efficiency: 1.0,
      target_switch_delay: 0.0,
      screening_factor: 0.0,
      aerial_targetability: 0.1,
      allocation_concentration: 0.5,
    },
    sides: [defenderSide, ...attackerSides],
  };
}

export function build1v1Config(
  defender: string,
  defenderCount: number,
  attacker: string,
  attackerCount: number,
  preset = "meme_canon",
): any {
  return {
    format: "1v1",
    rules: {
      win_condition: "elimination",
      time_cap_s: 1800,
      attackers_allied: true,
      targeting: "nearest",
      arena: { size_m: 800, spawn_radius_m: 300, terrain: "open" },
      preset,
      aggression_global: null,
      aggression_overrides: {},
      morale_break_threshold: 0.5,
      arrival_spread: 0.1,
      engagement_efficiency: 1.0,
      target_switch_delay: 0.0,
      screening_factor: 0.0,
      aerial_targetability: 0.1,
      allocation_concentration: 0.5,
    },
    sides: [
      { name: "defenders", role: "defend", include_you: false, groups: [{ species: defender, count: defenderCount }] },
      { name: "attackers", role: "attack", include_you: false, groups: [{ species: attacker, count: attackerCount }] },
    ],
  };
}
