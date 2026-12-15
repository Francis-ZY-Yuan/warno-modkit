# Operation Twin Strike: the showcase Operation

Early July 1989. A Soviet tank division's forward detachment must seize a road-junction village at the western edge of
Twin Cities, then hold it against two NATO blows, and decide whether to ask Front for one tactical nuclear strike on the
second. You play the Soviets.

> **v0.1 showcase.** Twin Strike is a demonstration of what the toolkit builds, not a polished or historical scenario.
> Its context, its formations and their orders of battle are fictional. It has been played on game builds 201602,
> 210942 and 211352. Its text is in English and Simplified Chinese; the Chinese, reviewed by a native reader but for
> the deck's names, the reserve's unlock and the briefing's later edit (written since), has not yet been seen in a
> Chinese play.
>
> Known issues:
> - **The deck:** the op's own deck, its page and platoon names and its reserve's page lock played on build 211352.
>   A mission restart is not yet played, and is on the play sheet.
> - **The loading screen** shows RedJuggernaut's stock deck, not the op's own. The game's out-game screens show the
>   menu's deck, which must be one of the game's; the op's script gives you its own deck as the battle loads, and
>   the buy menu shows it. Kept for now. The other route, untried: a stock deck of the same division with no groups
>   (`OP_BASE_SH_Ally_L`) as the menu's deck.
> - **The nuke's effects:** the game can slow down markedly after the strike, and the strike plays in fog, so the
>   second battalion isn't seen being hit.
> - **Balance:** untuned, and played only a handful of times, on Medium.
> - **The guns:** the division's guns fire from your allied camp, which no stock Operation does; in the first play,
>   allied guns placed at the start drove toward the front.
>
> Tell us what you see: each play becomes a record in the knowledge base.

[![Operation Twin Strike's authoring page: the map, in APP-6 symbols over the game's satellite picture of the cut](/docs/screenshots/twin-strike-map.jpg)](/docs/screenshots/twin-strike-authoring-page.jpg)

The authoring page, `docs/authoring-page.html`, is the design page this op was authored from: a schematic, not
gameplay (click the map for the whole page). GitHub shows HTML as source, so download the file and open it in a
browser. Map imagery from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or
endorsed by Eugen Systems.

Twin Strike is the toolkit's showcase example: a clone of the stock challenge Survivors (`modkit.ops.profile.SURVIVORS`)
moved onto a cut of the stock map Twin Cities (`modkit.ops.maps.TWIN_CITIES`, `twinstrike.map.CUT`)
[[custom-operation-from-stock-parts]] [[ai-grid-tiles-playable-zone]], with the player's camp flipped to the stock
Soviet-player shape (`modkit.ops.profile.SOVIET_PLAYER_CAMP_ROWS`) [[soviet-player-camp]]. It uses vanilla units only
and ships no Gameplay file [[gameplay-mod-relaunch]]. Its design is `docs/design.md`.

| `--content` | Scenario, mod folder | What it is |
|---|---|---|
| `op` | `challenge_OperationTwinStrike`, `TwinStrike` | The whole op: five phases, the division's fires, the strike, three difficulties, three endings and three defeats |

It installs beside Open Door and the probes: each has its own scenario, GUID, mod folder and menu texts, and Twin
Strike its own menu order, `OrderToChainMission` derived from its scenario GUID
(`modkit.ops.leveldesign.derived_menu_order`) [[content-identity-unique]].

Its Operations menu reads as a stock Operation's: a dated briefing in four numbered points, the forces line, the
background under the title and the two outcome texts, each in stock's form and length (`code/twinstrike/strings.toml`), under
the emblems of RedJuggernaut, the 79th Guards Tank Division's stock Operation (`profile.MENU_ART`, the toolkit's
`OpProfile.menu_art`). The map picture is its own card, generated at build time from Survivors'
(`modkit.ops.menuart`): retitled TWIN STRIKE, the cut of Twin Cities in place of Survivors' map, and on it the
Soviet ground in red with the star and the NATO ground in blue with its badge (`profile.CARD_ZONES`,
`profile.CARD_STICKERS`).

## The op

| Phase | What happens | Ends when |
|---|---|---|
| 0. Deploy | Buy and place the forward detachment in the north box (3,000 points, no income yet) | You launch the battle |
| 1. Assault | Take the village from its West German garrison, which holds it. Division guns offer a preparation fire on it. | The village falls: few of its defenders left and one of your command units inside. Lost at 20 min. |
| 2. Unlock | The division's reserve, the buy menu's last two pages, unlocks, with 8,000 points and an income of 500 from then on; NATO's recon moves north | 2 min |
| 3. Counter-attack | A US armoured battalion comes up both lanes, its recon screen first, then company teams with their air defence, each attacking your units once in the village; NATO fighters sweep the boxes. Fire missions on BOX W or BOX C, and one division fire plan. | The battalion is broken, or 15 min on (its survivors break off) |
| 4. Surprise | A West German Panzer battalion appears at the assembly area: it attacks in 5:00. Front offers nuclear release. A strike guts it; you finish it. | After a strike, the battalion broken (20 min at most); or the countdown runs out |
| 5. Hold | Hold the village; HOLD ON, on the village and in the objectives, shows the time left | 5 min after a struck battalion is broken; after withholding, until the second battalion is broken, up to 20 min; at once when NATO has no ground unit left |

You lose if NATO owns the village for 60 s, or none of your units is inside its zone for 3 min (from phase 2 on). A win is
Total (the village held, both battalions beaten: the first broken, the second destroyed or broken), Minor (held, but
you lost more than half of what you bought) or Major; the end dialog names it and whether the strike was released or
withheld. Difficulty moves the garrison's breaking point, the first battalion's company teams and the fire-mission
cooldown.

## Build

```
python build.py --content op [--out DIR]
```

`DIR` defaults to `twin-strike/op` in the build folder: `build/` beside your `modkit.local.toml` (in the working folder
without one), unless its `build_dir` or `MODKIT_BUILD` names another (`modkit.core.paths.build_root`). The output is the
mod folder (`TwinStrike/Config.ini`, `Gen/Version.ndf`, the scenario's `Definition`, `Details` and `Assets` packs),
`MANIFEST.tsv`, `dumps/` (a typed dump of each generated file) and `ts_overlay.png` (every item, the cut, the zones,
the circles and the arrivals on Twin Cities' Preview, for review). The build needs the stock extraction and the game
folder (the `warno-setup` skill). Nothing is read from either until a build runs: unconfigured, the build prints one
`FAILED:` line naming `warno-setup` and exits 1.

The folder is an Operation folder, so the folder commands work on it too (from the repository root):

```
python -m modkit.ops.operation check|build|page|sheet components/ops/examples/twin-strike
```

`build` writes to `twin-strike` in the build folder unless `--out` names another. It runs the package in `code/` as
your user, with nothing around it, and prints a line saying so: only the Studio's Build confines it.

Every gate of `modkit.ops.build` runs before anything is written (the end funnel and the script-effects gate among
them), and every written pack is read back. Twin Strike adds six extra gates (`code/twinstrike/profile.py`):

| Gate | What it holds |
|---|---|
| `units` | every unit the generated files name is in the game's unit database |
| `no-template-name` | no re-keyed or generated file still names Survivors |
| `grid` | the shipped playable zone and AI grid are the cut's: 40 tiles of the layout's own grid (`CUT.gate()`) |
| `zone-layout` | the shipped zones and arrivals keep stock's layout rules |
| `menu-order` | its menu order is no stock Operation's |
| `fire-range` | each fire's battery, created at `TS_GunSpawn`, is in your alliance, so your units never engage it, with every target inside each battery's range band from where it stands (`modkit.ops.gates.check_fire_range`); the build's own gate keeps every created unit inside the playable zone |

The camera paths file, the opening camera's and the strike's shot, is held to the camera gate when the build plans it
(`modkit.ops.maps.check_camera_paths`): stock's key shape, the move then its last key, the shot one key, every eye over
the map and at least 376,057 world units above the ground (stock's lowest start camera), and the last view and the
shot's inside the cut.

A failed gate prints one `FAILED:` line and exits 1.

## Install and play

`python -m modkit.core.install build/twin-strike/op/TwinStrike --title "Operation Twin Strike"` packs the built mod
folder as a zip with a one-click `.cmd` installer, in `share/` in the build folder (the `warno-ship` skill). Run the
installer, switch every Gameplay mod off, and play one run with the play sheet below beside you. Record what you see as
a trial (the `warno-record-finding` skill).

**On the Workshop:** Twin Strike is item
[3838528915](https://steamcommunity.com/sharedfiles/filedetails/?id=3838528915), and `WORKSHOP_ID` in
`code/twinstrike/profile.py` holds that ID, so every build writes it into `Config.ini`. The upload writes the ID into the
installed `Config.ini` only: a build that wrote `ID = 0` would reset it on the next reinstall, and the next upload would
create a second Workshop item instead of updating this one. (The share installer also keeps an installed non-zero ID
over a build's 0, and refuses a build with a different non-zero one.) What the first upload did to the installed files
is in [[workshop-upload-folder]]. The item's page, its title, description, main image and gallery, is kept in
[`workshop/`](workshop/) and checked against the live item with `python -m modkit.core.workshop check
workshop/item.toml` (the `warno-ship` skill).

## Play sheet

Play one run on Medium. Answer each question with what the map shows; a number or a yes/no is enough. Every phase
announces itself with a hint, so what you see can be matched to the sheet. (The first play's answers are trial
`2026-11-11-twin-strike-play1`, and the first on build 210942's are `2026-11-12-twin-strike-210942-play1`; this sheet
is for the next.)

**Loading and the deploy screen**
1. Does the op load, past the deploy screen, with the map clipped to the cut: the village in the south-west, your
   deployment box north of it, nothing playable east of the valley?
2. Does the buy menu show the deck's five pages, Forward Detachment HQ, Tank Battalion, Motor Rifle Company, Reserve:
   Tanks and Reserve: Support, with no switch to another view and no RedJuggernaut card anywhere? Do the engineers and
   scouts come in their MT-LBs and UAZs, and the two Konkurs-M ATGM teams in their BTR-80s? What do the two reserve
   pages look like before the fall (greyed, hidden, or shown but unbuyable), and can any of their cards be bought (the
   T-80Us, the Konkurs-M teams, the Buks and Kubs, the Su-24Ms among them)? Does buying from a platoon take the whole
   platoon, or a unit at a time?
3. Does the deploy screen open with a camera move of about 8 s, from high over the whole cut down to a view facing
   south, your deployment box in the near part of it and the village beyond? Does Escape skip straight to that view?
   Do you start with 3,000 points and no income?

**The guns** (no gun stands on the map at the start: friendly guns appear in the north-west forest corner for about 2
minutes per fire, then vanish)
4. Do friendly 2S7Ms or BM-27s appear in the north-west forest corner for each fire, stay there, and vanish about 2
   minutes later? Do your units leave them alone?
5. Does each ordered fire land where it was named, about 50 s after you answer: the village for the preparation fire,
   BOX W or BOX C for a fire mission, the fuller box for the fire plan? Does each battery fire one salvo and stop?

**Dialogs and hints**
6. Do the dialogs read right, and does each button do what the text says: the preparation fire (FIRE AT WILL / HOLD
   FIRE), the fire mission (ROCKET / ARTILLERY, then ALPHA / BRAVO), the fire plan, the release (Yes / No)?
7. Did you see each phase's hint: PHASE 1, the difficulty, the preparation fire's warning, "Village taken", PHASE 3,
   the first battalion broken (or breaking off), the second battalion, the release (granted or withheld), PHASE 5?
8. Are the labels where they belong: P1 and P2 on the village, BOX W and BOX C on their roads, the second battalion's
   countdown and STRIKE ZONE at the assembly area? Does B1's tanks-destroyed count match the Abrams you saw destroyed,
   by your units and by the guns?

**The battle**
9. AI pathing: do the first battalion's columns drive up the roads (the main road through BOX W; the east road through
   BOX C, then west across the stream) into the village, and once there keep attacking your units rather than stand?
   Does the garrison fight from the village (into the houses, or holding its ground)?
10. At the fall, did the village's zone turn yours, and at that moment did "Village taken" show, did 8,000 points
    arrive and then 500 a minute, and did the two reserve pages unlock (T-80U obr. 1989, Ka-50, the Konkurs-M teams
    in BTR-80s, the Buk and Kub SAM battery, the Su-24M cluster bombers and the rest)? Did the forces feel even
    against each battalion?
11. The frame rate at the peak, when the second battalion appears with the first's survivors and your force on the
    map: smooth, or stuttering?

**The strike** (answer Yes to the release). What it should look like: 25 s after Yes the camera flies to the
assembly area by itself; at 0:30 the game's own nuclear fireball and dust cloud rise on the battalion, with a few big
explosions, a ring of shell bursts and two white smoke columns round it; part of the second battalion dies in the
fireball, and the rest is left reeling for you to finish.
12. Did the release dialog show (after the fire plan too)? Did the camera fly to the zone in about 4 s, wherever you
    were looking, hold it about 11 s with your orders blocked, then hand control back? Does Escape skip the move?
13. Did the nuclear fireball rise on the assembly area (not elsewhere)? Sound, shake? Did the frame rate hold during
    the strike and after it (the 210942 play slowed after it, with no black smoke)?
14. Kill (new: kill by spawn tag): about half of the second battalion should die on Easy, 40 % on Medium, 30 % on
    Hard, tanks and Marders both. Roughly how many died? Did they leave wrecks, or vanish?
15. Damage and stun: did the survivors' vehicles drop to about half health (the probe showed this)? Did they stop
    firing or moving for a while, and for how long (the probe showed no sign of the stun)?
16. Did "FINISH THE SECOND BATTALION: N tanks left" show at the assembly area, count down as you killed tanks, and
    complete at 9 left with "The second battalion is broken"? Did the survivors fight back when you went in?

*Optional, a second run with the fog lift* (off by default: the probe saw the fog lift, not come back). Set
`STRIKE_FOG_LIFT = True` in `code/twinstrike/op.py`, rebuild and reinstall. Did the fog lift as the camera flew in (every
NATO unit showing, the division's guns too), and did it come back when control returned at 0:40?

**The end** (after a strike: once the second battalion is broken, HOLD ON counts down from 5:00 on the village and in
the objectives, BOX W and BOX C are done, and the end dialog comes at 0:00, or at once when NATO has no ground unit
left)
17. Did the end come so? Which ending was reached (the end dialog's first line and its last sentence), and on which
    difficulty?

**Supply**
18. Were the supply trucks (Ural-4320 ×4) and supply helicopters (Mi-8TZ ×2) on the HQ page from the start, and could
    they deliver supply to your units?

**The new pieces**
19. NATO fighters: did two F-15Cs come over BOX W about 2:30 into phase 3, and two over BOX C at 6:00? Did they leave
    once spent?
20. The empty-village warning: did it show only after your units had been out of the village's zone for 20 s, while P2
    counted the empty clock?

**A restart**
21. Restart the mission once from the in-game menu. Does it load again with no error, and does the deck show the same
    five pages, the reserve locked again?

## What the op stands on

- The Soviet player: the stock camp shape, as probe 3's `nuke_sov` built it, with the menu's deck RedJuggernaut's
  [[soviet-player-camp]].
- The deployment phase and its arrivals ending in the Soviet box: [[deployment-phase-recipe]], [[arrival-end-in-zone]].
- The garrison is pre-placed, standing from the start, and holds the village by stock's orders
  [[garrison-roe-and-hold]]; the second battalion and the fighters are pre-placed hidden and revealed:
  [[spawn-and-create-units]] [[scripted-air-sweep]]. The circles are detectors: [[detector-circles-only]].
- The economy: 3,000 points with no income, then 8,000 and an income at the fall, set by the balance's ratios
  (design 6.5) [[scripted-economy]].
- The deck: the op's own, exported from its script and named by the player's SetDeck, the order of battle on five
  pages of its own [[op-exported-deck]], their names in two dictionaries of the op's appended to the game's lists
  [[deck-names-from-op-dictionaries]], the reserve's two pages locked until the village falls with the buy menu held
  in its GROUPS view [[deck-page-lock]].
- The fall: a count in the village's command zone and a command unit in it, the place the game captures by, then the
  zone forced to the player [[count-race-forced-owner]] [[zone-capture-command-units]].
- The waves and lanes: [[fast-move-and-attack-keeps-roads]], each ending with an Attack on your units
  [[wave-ends-with-attack]]; B1's count, battalion 1's tanks created less those alive: [[kill-counts-by-type]].
- The fires: ShootOnPosition from a battery created for each fire in your allied camp, inside the playable zone, and
  removed after [[scripted-fires]] [[created-units-stand-in-zone]]; the dialogs [[dialog-reask-loop]]
  [[dialog-button-ingame-dictionary]].
- The strike: the game's tactical-nuke effect through the script's own wrapper, with 18 self-contained effects round
  it [[scripted-nuke-effect]] [[script-effects-self-contained]], the camera flown to the zone
  [[camera-shot-from-current-position]], an optional fog lift [[fog-switch]], then a
  share of the second battalion killed by its spawn tags and the rest in the zone damaged and stunned with ChangeStress
  [[changestress-damagetype-zero]], for you to finish.
- The endings: [[mission-ends-only-by-script]], phase 5's end clock shown as a stock objective timer
  [[objective-counters]]; the difficulty: [[difficulty-branches]].
- The opening camera: after LoadingDone, a three-key move from high over the cut down to the Soviet box and the
  village, then a snap to its last key, as stock opens a deployment-phase Operation; a snap before LoadingDone, as v0.1
  shipped, left the camera on the ground [[start-camera-before-loading-done]].

## Layout

- `operation.json`: the Operation document, the shape the Studio makes: the identity, the design (brief, phases,
  objectives, endings, the marks on the map) and `implementation`, which names the package in `code/`. The
  Studio's start screen opens a copy of it (Examples, Open a copy), and
  `python -m modkit.ops.storyboard components/ops/examples/twin-strike` draws its design page
- `build.py`: the command line (`modkit.ops.build.cli` over Twin Strike's profile and `CONTENTS`)
- `code/twinstrike/profile.py`: the identity and the profile (Survivors on the cut, the Soviet-player camps, the re-keying,
  the extra gates, the review picture)
- `code/twinstrike/map.py`: the cut, the named places, the zones, the arrivals, the FOBs and the opening camera;
  `python -m twinstrike.map overlay OUT.png` draws them on Twin Cities' Preview
- `code/twinstrike/forces.py`: the player's deck (its pages, platoons and cards, the reserve pages, the command units, the
  stock-names fallback), the force tables, the scale knob and the share thresholds
- `code/twinstrike/strings.toml`: the string table, English and Simplified Chinese side by side: one section per token, one
  key per language (`modkit.ops.strings.load`); the deck's page and platoon names among them
- `code/twinstrike/terms.toml`: the Chinese term table, each term's text and its source (`warno-localization`)
- `code/twinstrike/strings.py`: where the two tables are, each dialog's two stock buttons, and which dictionaries ship
- `code/twinstrike/op.py`: the mission: its items, its beats (the five phases, the losses, the fires, the strike, the
  difficulty and the end funnel), its script (`modkit.ops.mission.script_frame`) and its content

The tests are `components/ops/tests/test_twin_strike_*.py`, with `twin_strike_support.py` (which holds a step model of
the script runtime that the mission tests drive).
