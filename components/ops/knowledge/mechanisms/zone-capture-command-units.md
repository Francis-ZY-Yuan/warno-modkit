---
id: zone-capture-command-units
title: Only command units capture a zone, and an enemy command unit inside makes it neutral at once
status: PLAYED
last_verified: 211352 2026-11-18
source: exe-analysis
topics: [zones-and-map]
gates: [modkit.ops.gates.check_fall_zone]
trials: [2026-11-04-zone-capture-survey, 2026-11-06-probe2-play-run-a, 2026-11-17-twin-strike-211352-play3, 2026-11-18-twin-strike-211352-play4]
stock_precedent: every stock "AI controls zone" test belongs to a camp that also runs the skirmish AI (62 nodes in 11 Operations)
---
**What the game does.** In the Command phase, each tick, a command zone's owner is updated from the units inside it.
Only units with a commander module capture (every unit with `TCommanderModuleDescriptor`, scripted spawns included).
- No command unit inside: the owner is kept, after the capturer leaves too.
- A command unit of another side inside: the zone turns neutral at once (contested).
- Otherwise the zone goes to the side of the command unit inside.
- A capturer killed mid-capture leaves the zone neutral, and it stays neutral.

The update ignores the skirmish AI and the combat rule. `SetCommandZoneOwnerAndForceConvergence` sets an owner and
fills the zone so it holds ([[count-race-forced-owner]]).

**How we know.** The second probe: a scripted enemy command tank captured a zone, a player command tank won it
back, and a capturer killed mid-capture left its zone neutral for good.

**Gotchas.**
- How long a capture takes is unknown.
- A camp with no skirmish AI never brings command units on its own; a capture test for it needs scripted command
  units or a forced owner. A dead or contested command unit never captures, so do not hang a mission on it.
- No stock script orders a unit again after a `LaunchSmartOrder` Seize; remove or replace the unit instead.
- A test of what the game captures reads the command zone: `ConditionUnitDansZone`, `ZoneType = 1`, on the zone's
  own tag, counting commander-module units only. A detector circle inside the zone sees part of it, so the zone can
  turn while the test never holds: Twin Strike's fall read a circle at the village's centre, and in a play the
  village turned the player's with none of the fall's consequences, that circle the likely cause
  ([[2026-11-17-twin-strike-211352-play3]]). Read on the command zone, the fall followed the capture in the next
  play ([[2026-11-18-twin-strike-211352-play4]]). Derive the type list from the module, not from the "Commandant"
  search tag, which leaves some command units out. No stock `ConditionUnitDansZone` filters by an `AnyContrainte`,
  and no stock `AllContrainte` holds one, so several types are an `Or` of one `And[ConditionUnitDansZone]` per type,
  each filtered by `AllContrainte[Team, Type]` (the shape gate fails a single any-of filter). The fall-zone gate fails
  a test whose types are mostly commander-module units when it reads a circle or the deployment zones (ZoneType 0),
  or lists a type without the module; no stock script holds such a test.

<!-- referenced-by:start -->
## Referenced by

- Trials: [2026-11-04-zone-capture-survey](../trials/2026-11-04-zone-capture-survey.md), [2026-11-06-probe2-play-run-a](../trials/2026-11-06-probe2-play-run-a.md), [2026-11-17-twin-strike-211352-play3](../trials/2026-11-17-twin-strike-211352-play3.md), [2026-11-18-twin-strike-211352-play4](../trials/2026-11-18-twin-strike-211352-play4.md)
- Gates: [`modkit.ops.gates.check_fall_zone`](../../src/modkit/ops/gates.py)
- Skills: [`components/ops/skills/warno-new-operation/references/script-recipes.md`](../../skills/warno-new-operation/references/script-recipes.md)
- Examples: [`components/ops/examples/open-door/README.md`](../../examples/open-door/README.md), [`components/ops/examples/open-door/code/opendoor/op.py`](../../examples/open-door/code/opendoor/op.py), [`components/ops/examples/open-door/docs/design.md`](../../examples/open-door/docs/design.md), [`components/ops/examples/probes/README.md`](../../examples/probes/README.md), [`components/ops/examples/twin-strike/README.md`](../../examples/twin-strike/README.md), [`components/ops/examples/twin-strike/code/twinstrike/forces.py`](../../examples/twin-strike/code/twinstrike/forces.py), [`components/ops/examples/twin-strike/code/twinstrike/op.py`](../../examples/twin-strike/code/twinstrike/op.py), [`components/ops/examples/twin-strike/docs/design.md`](../../examples/twin-strike/docs/design.md)
- Records: [2026-11-17-twin-strike-211352-play3](../trials/2026-11-17-twin-strike-211352-play3.md), [2026-11-18-twin-strike-211352-play4](../trials/2026-11-18-twin-strike-211352-play4.md), [detector-circles-only](detector-circles-only.md)
<!-- referenced-by:end -->
