# warno-modkit

Make your own scripted Operations for [WARNO](https://store.steampowered.com/app/1611600/WARNO/): decision dialogs,
scripted fires, your own deck, phases, objectives and endings, on a stock map with stock units. Design one in your
browser, or build it in Python with Claude.

[![WARNO Studio: zones, arrivals and the first wave's arrow over the game's map](docs/screenshots/studio-map.jpg)](components/studio/guide.md)

*WARNO Studio with an invented demo Operation. Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown for
non-commercial illustration; not affiliated with or endorsed by Eugen Systems.*

**v0.1, an early demo.** Unofficial, and not affiliated with Eugen Systems; see [Notice](#notice).

## Choose your way in

| | WARNO Studio | The Claude Code plugins |
| --- | --- | --- |
| You work in | your browser: the map, the forces, the texts | [Claude Code](https://claude.com/claude-code), and Python |
| AI | optional: your own Claude Code (the `warno-studio` plugin connects it), Claude Desktop or another MCP app, following the same skills. It proposes; you apply or discard | Claude writes the Operation with you, following the toolkit's skills |
| Best for | designing by hand and seeing it on the map | full control of the script, and work on the game's files |
| Begin with | [Quick start](#quick-start-warno-studio), then [the guide](components/studio/guide.md) | [Quick start](#quick-start-the-claude-code-plugins) |

Both build through the same engine and the same checks, and an Operation is the same folder in both (`operation.json`,
and its code in `code/` when it has any). Either way you need WARNO on Windows, installed through Steam,
and Python 3.14 or newer. **You play the game; neither the Studio nor Claude ever launches it.**

| [![Forces and deck: both sides' starting units, with their pictures](docs/screenshots/studio-forces.jpg)](components/studio/guide.md) | [![The unit chooser, searched by name](docs/screenshots/studio-unit-chooser.jpg)](components/studio/guide.md) | [![A proposal from the connected AI, opened to show each line it changes](docs/screenshots/studio-proposal.jpg)](components/studio/guide.md) |
| --- | --- | --- |
| Set the units on each side | Find a unit by name, nation or kind | Read what the AI proposes, line by line |

## What you can make

**Operation Twin Strike**, the showcase, in play:

| ![Front offers a tactical nuclear strike, with the op's scripted objectives](docs/screenshots/twin-strike-nuclear-release.jpg) | ![The division's guns offer a preparation fire on the village](docs/screenshots/twin-strike-prep-fire.jpg) |
| --- | --- |
| Front offers one tactical nuclear strike; the objectives track the scripted phases | Mid-assault, the division's guns offer one salvo: fire now, or hold |

![The first NATO battalion's column under fire on the west lane](docs/screenshots/twin-strike-box-w.jpg)

Twin Strike is [on the Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3838528915); that copy has not
been checked on WARNO's newest build. Both example Operations come with their source and the design page they were built
from, and both open in the Studio as a copy (Examples, on its start screen):

| [![Operation Twin Strike: its authoring page's map](docs/screenshots/twin-strike-map.jpg)](components/ops/examples/twin-strike/README.md) | [![Operation Open Door: its authoring page's map](docs/screenshots/open-door-map.jpg)](components/ops/examples/open-door/README.md) |
| --- | --- |
| [Twin Strike](components/ops/examples/twin-strike/README.md): you play the Soviets | [Open Door](components/ops/examples/open-door/README.md): you play NATO |

The design pages are schematics in APP-6 symbols over the game's own map, not gameplay. The game's art in all these
pictures belongs to Eugen Systems ([NOTICE](NOTICE)).

## What works today

| | State |
| --- | --- |
| Twin Strike, built in Python | **played**, a handful of times |
| Operations made in the Studio | built, and passed every gate; **none played yet** ([two blind trials](components/studio/trials.md)) |
| Game build | played on 201602, 210942 and **211352**; Twin Strike loads on 212400. WARNO is now on 217301, **not yet checked** ([game versions](docs/game-versions.md)) |
| Maps | two of the game's maps are ready: Geisa and Twin Cities |

Expect rough edges. Play reports and issues are welcome: every play becomes a record in the knowledge base.

## Quick start: WARNO Studio

You also need [git](https://git-scm.com), which keeps each Operation's history. From a clone of this repository:

```
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install -e components/core -e components/ops -e components/studio
.venv/Scripts/python -m modkit.studio
```

It opens in your browser. Until it is pointed at your install it starts, but has no map or unit pictures and cannot
build: ask Claude Code to run `warno-setup`, or follow [its steps 3 to 7](components/core/skills/warno-setup/SKILL.md#steps)
by hand. Then [the guide](components/studio/guide.md) takes one Operation from the brief to a built mod. To have an AI
beside you, install the plugins below and add `warno-studio` (`claude plugin install warno-studio@warno-modkit`): Claude
Code started in the folder that holds the `.venv` then reaches the Studio over MCP. [The Studio's
README](components/studio/README.md#connect-an-ai) has the other ways to connect one.

An Operation may carry its own Python code, and building it runs that code. The Studio asks first, and on Windows runs it
confined; still, build only code from someone you trust
([what the confinement covers](components/studio/README.md#an-operation-written-as-code)).

## Quick start: the Claude Code plugins

```
claude plugin marketplace add <this repository: its git URL, or the folder of a clone>
claude plugin install warno-ops@warno-modkit
```

`warno-ops` brings `warno-core`. Then, in a project folder of your own:

1. **Set up:** ask Claude to run `warno-setup`. It makes a Python 3.14 venv, installs the packages, writes your
   `modkit.local.toml`, builds the stock corpus from your install and derives the load-time rules.
2. **Build an example:** ask Claude to build Operation Open Door
   ([by hand](components/ops/examples/open-door/README.md#build)).
3. **Play it:** install the built mod (`warno-ship` makes a one-click installer), switch every Gameplay mod off, and
   play with its play sheet beside you.
4. **Build your own:** `warno-new-operation` walks you from the smallest probe to a mission of your own. An Operation
   folder also checks, builds and pages from a terminal: `python -m modkit.ops.operation check|build|page|sheet|record
   <folder>` ([the Studio's README](components/studio/README.md#an-operation-folder-without-the-studio)).
5. **On the map instead:** `claude plugin install warno-studio@warno-modkit` adds WARNO Studio (`warno-setup` installs
   its package with the others, so run it again if you add the plugin later), and the `warno-studio` skill starts it
   and connects this session to it.

## Known limitations

> **Operations and Gameplay mods don't mix.** If any active mod changes unit data (a Gameplay mod, in the Mod
> Center's terms), starting an Operation makes WARNO relaunch with every mod switched off. Everything here therefore
> ships scenario-only, with stock units. There is a way around this, but it is outside the scope of this repo.

- **Two maps are ready,** Geisa and Twin Cities. Another takes a declaration of its stock files and a probe first.
- **Game updates** can stop a built mod from loading. After one, re-run `warno-setup`, rebuild, and play again before
  sharing ([game versions](docs/game-versions.md)).
- **The opening camera** starts in a map corner in Open Door and the probes: they set none. Twin Strike's opening move has
  not been seen in play yet.
- **Windows only:** the share installer is a Windows `.cmd`, and only Windows confines an Operation's own code.

## What is in the box

| Component | Holds |
| --- | --- |
| [`warno-core`](components/core) | setup from your own install; the game's file formats; the load-time checks a mod must pass; crash triage; packaging and sharing; the knowledge tooling |
| [`warno-ops`](components/ops) | the Operation engine, the Operation document and its folder commands (`modkit.ops.operation`), the build driver and its gates, the examples and the probes |
| [`warno-studio`](components/studio/README.md) | WARNO Studio, over `warno-ops`: the page, its MCP server for your own AI, and the `warno-studio` skill |

Before you launch, the toolkit runs the game's own load-time checks, derived from your WARNO.exe, as a gate, and checks
every active mod, Workshop items included, for a clashing menu order, map GUID or scenario id.

<details>
<summary><b>The skills Claude uses</b></summary>

Claude picks one by what you ask; you can also call one by name, as in `/warno-core:warno-setup`.

| Skill | Plugin | Use it to |
| --- | --- | --- |
| `warno-setup` | core | point the toolkit at your install, install the packages, build the stock corpus, derive the load-time rules |
| `warno-stock-precedent` | core | check the knowledge and search stock before relying on anything unproven |
| `warno-gates` | core | run the gates, and add one that models the game's own lookup |
| `warno-launch-triage` | core | go from the game's error to the cause, and end with a gate |
| `warno-probe-and-playtest` | core | design a probe, hand a build over, debrief the play |
| `warno-ship` | core | share a played mod: the one-click installer or the Steam Workshop |
| `warno-localization` | core | put a mod's text into another language: the game's own labels, the language's military register and term table (Simplified Chinese first), a native review |
| `warno-record-finding` | core | record a trial and update what it proved |
| `warno-new-component` | core | add a component in the standard shape |
| `warno-new-operation` | ops | build a new Operation from the examples |
| `warno-op-storyboard` | ops | make an Operation's design page (map, phases, objectives, order of battle) and publish it |
| `warno-studio` | studio | start WARNO Studio, connect Claude Code to it over MCP, and find the skill for each of its steps |

</details>

**The knowledge base** holds what the game really does, one fact per file, each with how it was proven and on which game
build. Start at [knowledge/README.md](knowledge/README.md); a failed launch starts at
[the symptom index](knowledge/symptoms.md). [The case study](docs/case-study.md) tells how Open Door was built and played.

## What reads your game, and why

The toolkit ships no game data beyond the pictures in its documentation. `warno-setup` builds what the components need
from your own install, read-only, and never writes to the game folder. One module of `warno-core` reads your own game
executable, read-only, to find the load-time checks your mod must pass, and reads the error message in your own crash
dumps. It writes nothing to the game and does nothing else with it.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) has the development setup, the tests and the checks before a commit. To report a bug, a
play or a correction, see [MAINTAINERS.md](MAINTAINERS.md).

## Prior art and credits

As far as we know (November 2026), this is the first public toolkit that builds complete scripted single-player
Operations for WARNO outside Eugen's editor. The nearest earlier work does the same for Eugen's older game R.U.S.E.

warno-modkit builds on earlier work by the Eugen modding community.
- **Wargame:** Eugen's binary formats were documented and implemented publicly for the Wargame games by
  moddingSuite (is-consulting/moddingSuite and the kilivan4iK fork) and ev1313's wgrd tools, among others.
- **Current WARNO builds:** [murmax/WarnoArmyGeneralFramework](https://github.com/murmax/WarnoArmyGeneralFramework)
  builds standalone Army General campaigns.
- **What was used:** that framework's source and moddingSuite's format notes were a reference for several format
  details here (compression modes, value tags, archive checksums and alignment, dictionary key order).
- **Two practices followed:** this toolkit follows two of the framework's practices. It clones a stock scenario to a
  new identity rather than overriding it, and it pins each build to the exact game files it was checked against.
- **The code:** the code here is the project's own, checked against the files of a WARNO install.

Related projects, as of November 2026:
- [sneadtristen6/R.U.S.E-2.0-Project](https://github.com/sneadtristen6/R.U.S.E-2.0-Project) authors Operation
  mission scripts for Eugen's R.U.S.E.
- PiggiesAndBear's ndfbin editors edit WARNO's compiled unit and deck data, and the same author's agent skill covers
  WARNO NDF modding.
- [dary1337/YSM_Installer](https://github.com/dary1337/YSM_Installer) installs and activates WARNO mods.
- [Ulibos/ndf-parse](https://github.com/Ulibos/ndf-parse) parses NDF text.
- Eugen Systems' own modding tools and manuals document the mod layout this toolkit packages for.

If we have missed or misdescribed a project, see [MAINTAINERS.md](MAINTAINERS.md).

## Notice

warno-modkit is unofficial. It is not affiliated with, endorsed by, or supported by Eugen Systems. WARNO is a
trademark of Eugen Systems, and its name is used only to say what the toolkit works with.

- **No game data.** Apart from the pictures [NOTICE](NOTICE) lists, the repository contains no files, tables, text or
  other data from WARNO. The tools act only on your own install, and the mods they help you make contain modified
  Eugen game data, which stays under Eugen's end-user licence agreement.
- **Single-player scope.** Everything here is for single-player scenario mods. Nothing here modifies the game's
  executable or touches multiplayer.
- **Not legal advice.** The tools are provided as they are. Back up your saves and your mod folder before installing
  anything.

The full text is in [NOTICE](NOTICE).

## Licence

The repository's own code and text are under the MIT licence: see [LICENSE](LICENSE). That licence grants nothing over
WARNO, its executable or its data (see [NOTICE](NOTICE)). Where to send requests, corrections and removal requests
is in [MAINTAINERS.md](MAINTAINERS.md).
