# Screenshots

These are pictures of mods made with this toolkit: in-game pictures, and the example Operations' authoring pages
(design schematics drawn over the game's own map pictures). WARNO's art in them belongs to Eugen Systems; they are
here only to show what the toolkit makes. See [NOTICE](../../NOTICE). The folder also holds the toolkit's own screens:
WARNO Studio (`components/studio`), shown with an invented demo Operation, some with the game's map imagery and unit
pictures in them.

The rule, enforced by the hygiene gate: each file is a JPEG, under 512 KiB, with no metadata (no Exif, XMP, IPTC or
comment segment), and is listed below with a one-line caption. Commit a picture and its line together.

To make one from a full-size capture, use ffmpeg. The bitexact flags stop ffmpeg writing its own comment segment:

```
ffmpeg -i capture.png -map_metadata -1 -flags +bitexact -fflags +bitexact -q:v 4 name.jpg
```

Raise `-q:v` (lower quality), or add `-vf scale=1600:-1`, if the file is over 512 KiB.

## Screenshots

Map imagery in the four authoring-page pictures: from WARNO, (c) Eugen Systems, shown for non-commercial
illustration; not affiliated with or endorsed by Eugen Systems.

- `open-door-map.jpg`: Operation Open Door's authoring page, its map: the plan in APP-6 symbols over Geisa's minimap. A schematic, not gameplay.
- `open-door-authoring-page.jpg`: the whole of Operation Open Door's authoring page (`components/ops/examples/open-door/docs/authoring-page.html`), scaled down.
- `twin-strike-map.jpg`: Operation Twin Strike's authoring page, its map: the plan in APP-6 symbols over the game's satellite picture of the cut. A schematic, not gameplay.
- `twin-strike-authoring-page.jpg`: the whole of Operation Twin Strike's authoring page (`components/ops/examples/twin-strike/docs/authoring-page.html`), scaled down.
- `twin-strike-nuclear-release.jpg`: Operation Twin Strike in play (v0 demo): Front offers one tactical nuclear strike on the second NATO battalion's assembly area, and the objectives track the scripted phases.
- `twin-strike-prep-fire.jpg`: Operation Twin Strike in play (v0 demo): during the assault, the division's guns offer one salvo on the village: fire now, or hold.
- `twin-strike-box-w.jpg`: Operation Twin Strike in play (v0 demo): the first NATO battalion's column comes under fire on the west lane.
- `twin-strike-workshop-preview.jpg`: Operation Twin Strike's Steam Workshop main image: the West German battalion after the strike, with the title and "The first custom Operation on the WARNO Workshop" (`components/ops/examples/twin-strike/workshop/`).
- `twin-strike-workshop-01-briefing.jpg`: Twin Strike's Workshop gallery, 1: the Operations menu with its briefing and map card (build 210942).
- `twin-strike-workshop-02-village.jpg`: Twin Strike's Workshop gallery, 2: holding the road-junction village (build 210942).
- `twin-strike-workshop-03-fire-boxes.jpg`: Twin Strike's Workshop gallery, 3: the US task force counter-attacks into the fire boxes (build 210942).
- `twin-strike-workshop-04-nuclear-release.jpg`: Twin Strike's Workshop gallery, 4: Front's nuclear release dialog (build 210942).
- `twin-strike-workshop-05-after-the-strike.jpg`: Twin Strike's Workshop gallery, 5: the second battalion after the strike, stunned under the smoke (build 210942).

The studio pictures below show the studio's own screens with an invented demo Operation, Operation Example, and no
game imagery: no map picture, unit picture or game text.

- `studio-brief.jpg`: WARNO Studio, step 1, Brief: the demo Operation's intent, goals, non-goals, anti-goal and risk, with the eight steps along the top.
- `studio-map-no-picture.jpg`: WARNO Studio, step 2, Map and zones, with the Picture layer off: the demo's playable area, zones, points, arrivals and the first wave's arrow on the map's grid.
- `studio-proposal.jpg`: WARNO Studio, step 3, Phases and objectives: a proposal from the connected AI, opened to show each line it changes, before Apply.
- `studio-comment-thread.jpg`: WARNO Studio: a comment pinned on the counter-attack's deadline, and the connected AI's reply in its thread.
- `studio-ai-connected.jpg`: WARNO Studio's top bar: AI connected, and Connect an AI saying which agent used the studio in the last few minutes.
- `studio-presentation-zh.jpg`: WARNO Studio in Simplified Chinese, step 5, Presentation: the demo's texts in US English and Simplified Chinese.
- `studio-implementation.jpg`: WARNO Studio, step 6, Implementation: the demo Operation moved to code, a Python package its AI wrote.
- `studio-build-consent.jpg`: WARNO Studio, step 7, Build and trial: before a build runs the Operation's own code, the studio lists the file and asks; under it, trial 1's failed build and why.
- `studio-history.jpg`: WARNO Studio's History: every change, newest first, by hand or by the AI (`ai:mcp`), each one restorable.

The studio pictures below show a copy of the example Operation Twin Strike (Open a copy on the start screen), with no
game imagery: its texts are the example's own.

- `studio-step-skills.jpg`: WARNO Studio, step 1, Brief, with the side panel folded: the line under the steps names the skills for this step (Skills: warno-new-operation, warno-stock-precedent).
- `studio-debrief-record.jpg`: WARNO Studio, step 7, Build and trial, the debrief: A knowledge record of this play, with its draft open to mend before it is saved. An example draft: no game was played for it.

The studio pictures below are taken with an install configured, still with the invented demo Operation;
each shows game imagery, so each caption carries the attribution.

- `studio-start.jpg`: WARNO Studio's start screen: the demo Operation and a copy of Operation Twin Strike with their maps' thumbnails, the toolkit's examples under Examples, each with Open a copy, and New Operation on a stock map. Screens of the studio. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or endorsed by Eugen Systems.
- `studio-map.jpg`: WARNO Studio, step 2, Map and zones: the demo's playable area, zones, points, arrivals and the first wave's arrow over the game's map picture. Screens of the studio. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or endorsed by Eugen Systems.
- `studio-playable-area.jpg`: WARNO Studio, step 2: Playable area lists the areas that can be cut out of the map, each with its size and place. Screens of the studio. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or endorsed by Eugen Systems.
- `studio-forces.jpg`: WARNO Studio, step 4, Forces and deck: the demo's starting units with their pictures, names, counts and spawn points. Screens of the studio. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or endorsed by Eugen Systems.
- `studio-unit-chooser.jpg`: WARNO Studio, step 4: the unit chooser, searched by name, filtered by side, nation and kind, with a unit's cost and the division that fields it. Screens of the studio. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for non-commercial illustration; not affiliated with or endorsed by Eugen Systems.
