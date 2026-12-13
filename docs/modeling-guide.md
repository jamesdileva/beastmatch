# Beastmatch — Modeling Guide (R1-lite)

How researched facts become game stats. Companion to `architecture.md` §6.2
and `data/sources.yaml`. **Status: R1-lite (2026-12-12)** — only the
tornado-flagged stats were researched (rat bite throughput, gator damage,
hawk dive/strike). All other species/stats remain explicitly modeled
placeholders pending full R1/R2.

## 1. The HP/damage scale

Game HP is a *relative wound-severity scale anchored at human = 100 HP*,
not a physical unit. `damage_per_hit` means "wound severity of one
connecting hit on that scale." There is **no direct Newton→HP conversion**:
bite force, tooth pressure, wound volume, and anatomy (tooth rows, death
roll, talon puncture + thoracic compression) all matter. We therefore map
measured performance into **severity bands** and record the reasoning in
each stat's `note`. YAML `confidence` reflects confidence in the *game
value after conversion*, which is usually lower than confidence in the
underlying measurement.

## 2. Bite force → damage_per_hit

| Band | Meaning | Game damage | Example |
|------|---------|-------------|---------|
| Shallow puncture | breaks skin, minor bleeding | ~1 | rat incisor bite |
| Puncture + grip | talons penetrate/constrict small prey | ~5 | hawk strike |
| Catastrophic crush | bone-capable tooth pressures, crush/sever | 60–90 | alligator bite |

Worked examples (R1-lite):

- **Rat (src_rat_bite_broyde2021):** maximal static incisor bite force for
  the rat model ≈ **56.8 N** (muscle-property-based model; molar-position
  estimates are lower, ~10–20 N, in young females —
  src_rat_molar_winkler2024). Forensic literature shows rodent incisors
  produce serrated soft-tissue lacerations (src_rat_wound_tsokos1999):
  real penetration, shallow depth. → `damage_per_hit = 1.0` (unchanged),
  confidence low (conversion).
- **Alligator (src_gator_bite_erickson2012):** taxon-representative
  molariform bite force **5,117 N at mean body mass 142 kg** (range
  2,442–9,452 N); bite force scales with body mass^0.708. At our 230 kg
  animal: ≈ **7.2 kN molariform / 4.7 kN caniniform**. Tooth pressures
  (hundreds of MPa in most taxa) far exceed bone shear strength
  (65–71 MPa). → `damage_per_hit = 70` (was 45 modeled), confidence low.
  The death roll is represented separately by the `sweep` ability
  (targets_per_hit = 2), not folded into damage.

**R2 comparative bite forces (2026-12-13).** Dry-skull lever models
(src_carnivore_bite_rozycka2024) estimate canine/carnassial forces of
lion 2609/4567 N, wolf 1141/2426 N, brown bear 1627/3176 N; the only
in-vivo lion measurement is a 100–120 kg lioness at 1594 N incisors
(src_lion_bite_measured2023). Gorilla FEA modelling puts a female
specimen's molar bite near 1723 N (src_gorilla_bite_fea2010) — popular
"1300 PSI" claims are unmeasured and unused. Adjustments made:
lion damage 38→42, wolf 14→18 (lever models underestimate canid bites;
Ellis et al. 2008 found models at 39–61% of stimulated in-vivo means);
bear/gorilla/bull damage values retained but re-provenanced (bear =
claw/crush proxy, gorilla = swat/grab proxy, bull = charge+gore trauma
per src_bull_gore_intech2022 — no cattle bite-force data exists).
Hunter aimed rate was corrected to the FM 23-10 bolt-action band
(10–15/min): nominal 0.4→0.2 shots/s. Gator armor gained measured
support (osteoderm axial strength ~65 MPa; src_gator_osteoderm_chen2014)
but its game conversion stays modeled.

Rat throughput caveat (from Step 1 tornado): in Tier A the three stats
`damage × attack_rate × p_hit` act as one product. Researching bite force
pins only the damage factor; rat `attack_rate` (repeated biting in
contact) and `p_hit` vs large moving animals remain modeled assumptions
and dominate the remaining uncertainty.

## 2b. Roster expansion (post-v1, 2026-12-13)

Added with the same research-first rule: tiger (200 kg, Rozycka 2024
canine/carnassial 3375/4172 N → damage 55), African elephant bull
(5000 kg, ADW running gait to 24 km/h → speed 7 m/s; damage 120 is a
modeled tusk/trample charge proxy — no bite-force analogue exists),
hippopotamus (1500 kg, ~30 km/h reported; damage 110 modeled from tusk
gape/charge — popular "3× lion bite" claims are unmeasured and unused),
reticulated python (75 kg large female, ~1 mph travel; constriction
suffocation modeled as melee damage/sec, `grapple` has no separate
Tier A effect yet), and army ants *Eciton* (workers 3–12 mm, colonies
of 150k–700k; per-ant stats are a swarm-integral stand-in). Ants are
**Tier-A-only in practice**: column advance is ~20 m/h at colony scale,
so from the standard 300 m ring they never arrive inside the time cap
(use small spawn radii or defenders), and 100k+ agents are impractical
for Tier B. Orcas/sharks remain deferred — they need water terrain,
which is a separate backlog item. All five are available in Builder/
1v1/FFA/calibration (suite grew 15→19 cases, all four new cases PASS
at ±5pp); the canonical meme Solver stays the core 9 by design.

## 3. Hawk dive/strike mechanics → hit_and_run

What the literature actually measured for the red-tailed hawk
(*Buteo jamaicensis* — our hawk stand-in):

- **Strike kinematics (src_hawk_strike_goslow1971):** short perch/direct
  strikes; feet velocity ≈650 cm/s at impact, toes extend ~12 ms before
  contact and close 22–32 ms after. Red-tails are *slower* strikers than
  accipiters/falcons; the popular "120 mph stoop" figure is a falcon-style
  claim with no red-tail measurement behind it and is **not used**.
- **Grip force (src_hawk_grip_ward2002):** live red-tails (mean mass
  1,358 g) produced mean grip force ≈ **72 N**. Hawks kill mainly with
  their feet (puncture + thoracic compression —
  src_hawk_grip_sustaita2010), not impact shock. → `damage_per_hit = 5`
  retained, mass updated to 1.35 kg.
- **Strike success (src_hawk_hunt_orde1977):** 78.8% of 169 observed
  strikes succeeded against small prey (perch strikes most successful;
  soaking/soaring strikes least). Arena targets are large, alert, and
  dangerous — not unaware rabbits. → `p_hit_base` lowered 0.6 → **0.45**
  (modeled adjustment, confidence low).
- **Cycle:** no direct measurement of repeated-strike cycle time in
  sustained combat exists in these sources. `hit_and_run`
  (dive 2 s / recover 6 s) remains a modeled assumption.

## 4. Armor and the rat-vs-gator question

Tooth *pressure* determines initial penetration; total bite *force* and
tooth size determine depth/volume. Rat incisors are sharp (high pressure
at the tip) but rate-limited in total energy — against thick hide /
osteoderms the wound stays shallow. The engine's `effective_damage`
(`min_frac`: even fully-armored targets take ≥5% of nominal damage)
encodes exactly this: rats tickle gators but need absurd exposure time.
Gator `flat_armor` itself remains a modeled placeholder (R2 item);
the Step 1 tornado showed ±3 armor moved outcomes only ~7pp anyway.

## 5. Human HP and screening (decision, not measurement)

Step 1 showed human HP is the #2 outcome driver (51pp swing) — largely
because Tier A v1 lets attackers reaching the centre contact "you" in
proportion to surface area, with **no defender screening/body-blocking**.
Decisions for R1-lite:

- Human HP = 100 retained purely as the scale anchor (§1), confidence low.
- No screening factor added yet; it is a Tier A *fit parameter* candidate
  for Sprint 7 calibration against Tier B (where defenders physically
  occupy space between attackers and "you").
- Any future HP change must be reported as a model change, not research.

## 6. Sources policy

- Only sources actually read (abstract/full text via publisher or PMC)
  enter `data/sources.yaml`; popular-media figures (120 mph dives,
  "200 psi grip") without measurement provenance are explicitly rejected
  in notes rather than cited.
- Each YAML stat referencing a source keeps `confidence` for the
  *converted game value*; the source's own measurement quality is
  described in `sources.yaml` notes.
