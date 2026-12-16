# What two blind trials showed

Two trials, in December 2026, asked whether an AI that knows only a goal can make a known Operation through the Studio
alone. Both reached a built mod that passes every gate. **Neither mod has been played**, and both ran on game build
212400, which is not among the kit's `VERIFIED_BUILDS`. The [guide](guide.md) says how to work the same loop yourself.

**Since the trials** the Studio has changed in ways they did not exercise: its library now serves the skills of every
installed component, which each step names; Twin Strike and Open Door are Operation folders that open in the Studio as a
copy, so a blind trial of either would have to hide them too; and a debrief drafts a knowledge record. What follows is
what the trials saw at the time.

## How they were run

```mermaid
flowchart LR
    goal[/a goal in a modder's words<br/>no coordinates, no code/] --> author
    author([author agent<br/>the Studio's MCP tools only]) -- proposals, replies --> studio[(WARNO Studio)]
    modder([modder<br/>the page only]) -- Apply, clicks, Build, debrief --> studio
    studio --> mod[/built mod, gated/]
```

| | Open Door copies | Twin Strike rebuild |
| --- | --- | --- |
| Author | a smaller model, headless, an empty folder, the Studio's MCP tools and nothing else | the same |
| Modder | a script: applied proposals, agreed to run the code, pressed Build | a larger model, seeing only the page |
| Hidden from the author | the reference Operation's code and the tables that hold its places and forces | its files and records, and every sentence of the kit that names it |
| Repairs | the Studio was fixed between runs; within a counted run, every repair was the author's | every repair was the author's |

A run whose author read design values of the reference, through sentences in the kit's general records that cite it, was
not counted.

## What was reached

| Trial | Counted runs | Result |
| --- | --- | --- |
| Open Door, copied blind | 4 | 3 built and passed every gate; the first, before the library and `view_map` existed, did not reach Open Door |
| Twin Strike, rebuilt | 1 (of 3) | passed every gate at the fourth build, then a second trial built after a rehearsal debrief |

- **Places.** In two Open Door runs the author guessed villages and put some in the wrong place. Since the author asks
  (`ask_for_places`), the last run asked for all eleven places before writing anything and built at the first press. Its
  modder answered with the reference's true places, so this shows that the author asks and uses the answer, not that it
  can find a place.
- **Twin Strike** matched the real one closely: the same cut of the map, phases, deadlines, objectives, economy, endings
  and deck pages. Most numbers came from the modder's brief, so they show that numbers survive the loop, not that an agent
  found them. Two weaker points were the author's: losses read in a circle rather than the zone
  ([[detector-circles-only]]), and fire missions that can overlap.
- **What stopped a build**, each named by a gate and mended by the author: a timer and a unit group sharing a name, a shape
  stock never uses there, guns too near their target, code that read `operation.json`, a flag under the menu card's photo.
- **The rehearsal.** A debrief marked "rehearsal, not a play" reported an invented fault. The author found no cause and
  said so, and mended a real fault it met on the way (each message on screen held the mission up). This exercised the fix
  loop and proves nothing about play. The trial's install went into an empty practice folder, not the game's.

## What the gates missed

The first passing Twin Strike build lacked some of the design's unit rows: a company's carriers, a battalion's infantry
vehicles, the scout cars. No gate checks that every unit the design names reaches the mod. The modder found it on the
Forces and deck step, under **In the built mod**. A gate for it is not yet written.

## Open findings on the page

| Finding | |
| --- | --- |
| Nothing tells whether the AI is busy or stuck | **open** |
| While a build runs, the previous build's result stays below it | **open** |
| Play says Done once any report is saved, even one that says nobody played | **open** |
| The answer to a report sits under an old comment, not on Diagnose | **open** |
| Forces, Presentation and Implementation say Ready before anything is written | open |
| A build gives no step or estimate | open |
| "Saving..." stays for a minute while the first checks warm up | open |
| A mended fault stays red until the next check ends | open |
| "Next: build" only opens the Build step | open |
| Ship asks for `workshop/item.toml`, which a designer cannot make on the page | open |
| "Running the gates" means nothing to a designer | open |
| The modder's own replies show only in the thread | open |
| The second trial's play sheet does not say what to look at to check the fix | open |
| For an Operation written as code, the Open Door copies' zones were not on the page's map at the time | open |

Nine more found in the trials were fixed during them, among them an empty first page, a proposal that could not be read
before Apply, and no notice that a proposal had come. The last fixes have tests but no agent has used them yet.

## Not proven

Everything that needs a play: that the mods load, that each phase starts and ends, that units ride and arrive, the fires,
the camera, the menu card and the Chinese on screen, balance and length. The Chinese texts are not reviewed.
