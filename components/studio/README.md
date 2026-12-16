# WARNO Studio

A local web app to make scripted Operations, from the brief to the Workshop: the design, the real map, the forces, the
texts, the mission, then build, play and debrief. It edits one document, `operation.json`, which compiles into the same
`modkit.ops` objects the Python examples build (`modkit.ops.operation`), so the build driver and every gate run
unchanged underneath. It is the same suite of skills on a second interface: each of its steps names the skills that say
how it is done, and an AI you connect reads those skills. It never launches WARNO.

It reads the map pictures, the unit database and the units' names and card pictures from your own install and ships none.

**New here?** [The guide](guide.md) takes one Operation from the brief to a built mod with an AI beside you, step by
step. [What two blind trials showed](trials.md): agents with only its tools built two known Operations that pass
every gate. Operations made in the Studio have been built and gated, never played.

| | |
| --- | --- |
| ![The Brief step of a demo Operation, with the eight steps along the top](/docs/screenshots/studio-brief.jpg) | ![A proposal from the connected AI, opened to show each line it changes](/docs/screenshots/studio-proposal.jpg) |
| The eight steps along the top, here at the Brief | An AI's proposal, read line by line before Apply |
| ![Before a build runs an Operation's own code, the studio lists the file and asks](/docs/screenshots/studio-build-consent.jpg) | ![History: every change, by hand or by the AI, each restorable](/docs/screenshots/studio-history.jpg) |
| A build asks before it runs new code; a failed build says why | History: every change is a commit, restorable |

The pictures show an invented demo Operation, and some a copy of the example Twin Strike. [The guide](guide.md) has a picture of each step.

## Start

You need Windows, WARNO, [git](https://git-scm.com) (each Operation's history is a git repository) and Python 3.14.
Make a venv in your project folder, install the three packages into it, core first, and start the studio with that
venv's Python:

```
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install "<core>" "<ops>" "<studio>"
.venv/Scripts/python -m modkit.studio
```

- **With the Claude Code plugins**, `<core>`, `<ops>` and `<studio>` are the plugins' folders: `claude plugin list
  --json` gives each `warno-*` plugin's `installPath`. Name all three in one command, so that each package comes from
  its plugin's folder and pip fetches only the other dependencies; run it again after a plugin update. This is
  `warno-setup`'s step 2, and the `warno-studio` skill starts the studio.
- **From a checkout of this repository**, install them editable instead: `.venv/Scripts/python -m pip install -e
  components/core -e components/ops -e components/studio`.

The `warno-setup` skill points the toolkit at your install; until then the studio starts, and says what is missing.
It opens http://127.0.0.1:8765/ in your browser (`--port N`, `--no-browser`) with a key in the address, and stops with
Ctrl+C. The key is new at each start: the page keeps it and takes it out of the address bar, and the terminal prints the
whole address, to open again if the tab is closed. Without the key the studio answers nothing but its page and the stock
pictures. The first checks after a start take about half a minute, because they survey the stock files; you can edit
meanwhile.

Your Operations are in the `studio` folder beside the toolkit's build folder, or in `warno-studio` beside the checkout
when the build folder is inside one; the terminal prints which. Set `MODKIT_STUDIO_HOME` to choose another folder,
outside the checkout. A build of an Operation [written as code](#an-operation-written-as-code) also keeps a copy of
Python, the kit and the stock files it reads in `%LOCALAPPDATA%\modkit-studio`.

### Who can reach it

The studio listens on 127.0.0.1, which every program on the computer can reach, and which a web page in your browser can
send requests to. It holds your Operations, runs the code of an Operation written as code, and installs mods, so:

- **A web page of another site**, in your browser, gets nothing: the studio answers only to its own address and port
  (so a site that renames itself to your computer's address is refused), refuses a request that another site's page
  sends (`Origin`, `Referer`, `Sec-Fetch-Site`), and takes no request to its API without the key, which such a page
  cannot read and cannot send.
- **Another user of the computer** gets nothing either: the keys are in your browser and in a file under your own
  `%LOCALAPPDATA%`, which only you and the administrators may read.
- **An agent** (the [MCP server](#connect-an-ai)) has a key of its own, which reads, proposes, asks and replies. It cannot
  apply a proposal, agree to run code, build or install, and is not told the code's consent digest: only you, on the
  page, do those.
- **A program that runs as you** is not kept out. It can read both keys, from your browser's files and from the agent's
  key file, and do all you can do on the page. Run nothing you do not trust under your own account.

## The page: from brief to ship

The start screen makes a new Operation on a stock map, opens a `storyboard.json` as one, or opens a copy of one of the
worked examples (Examples, Open a copy). Twin Strike and Open Door are Operation folders in `warno-ops`, each an
`operation.json` and its package in `code/<package>/`, written as code; opening one copies the folder into your
workspace, never edits the example itself, and you agree to its code before its first build. An agent can list them
(`list_examples`) and propose that copy too (`propose_example`). Along the top of an open Operation are its eight steps,
each with how far it is and why, and the skills that say how it is done. Nothing forces the order.

| | |
| --- | --- |
| ![The start screen: your Operations with their maps' thumbnails, the worked examples under Examples, and New Operation](/docs/screenshots/studio-start.jpg) | ![Map and zones: the design over the game's map picture](/docs/screenshots/studio-map.jpg) |
| The start screen, with the examples to open a copy of | Map and zones, over the map picture read from your install |
| ![Forces and deck: starting units with their pictures and names](/docs/screenshots/studio-forces.jpg) | ![The unit chooser, searched by name and filtered by side, nation and kind](/docs/screenshots/studio-unit-chooser.jpg) |
| Forces and deck, with the units' own pictures and names | The unit chooser |

*Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown only to illustrate the tool; not affiliated
with or endorsed by Eugen Systems.*

![The Brief step of a copy of Twin Strike; the line under the steps names this step's skills](/docs/screenshots/studio-step-skills.jpg)

*Under the steps, the line for the open one: how far it is, and the skills that say how it is done (here the Brief's,
`warno-new-operation` and `warno-stock-precedent`).*

| Step | By hand there |
| --- | --- |
| **Brief** | what the Operation is for: intent, goals, non-goals, anti-goals, risks |
| **Map and zones** | the playable area, zones, points, arrivals, and the plan: arrows, circles, units and words, phase by phase |
| **Phases and objectives** | the phases with what ends each and its deadline, objectives, endings, difficulty, economy |
| **Forces and deck** | who stands on the map from the start, the deck (count, transport, experience, page), arrivals, and the design's order of battle; after a build also what the mod itself has, read from its files; a unit is chosen by side, nation, division and kind, or by its name, with its cost and the divisions that field it in view |
| **Presentation** | every text, in any language |
| **Implementation** | a [recipe](#the-document) (what to hold and how long, waves and messages) or [code](#an-operation-written-as-code) |
| **Build and trial** | the [trial loop](#build-and-play) |
| **Ship** | what the `warno-ship` skill asks for before an upload, there or missing, with the Workshop item checked as `modkit.core.workshop.validate` checks it (an ID of 0 is no problem before the first upload, which gives it one); the studio uploads nothing |

- **The map, by phase.** The bar under the map steps through the phases (as do the left and right arrow keys, with no zone, point or area
  selected); a mark shows in the phases you
  give it. Only some areas can be cut out of a map: Playable area lists them, each with
  its size and place, and you choose one there or on the map. A new Operation on Twin Cities can be cut anywhere on the
  whole map; one made before keeps the small part of it that Twin Strike plays on (`map.layout`). No cut of Twin
  Cities' whole map has been played yet. The arrow keys move the selected zone or point; with Ctrl
  they resize a zone that is a box, and with Shift they go farther.
- **The flow strip** at the bottom has a recipe's waves and messages on a time axis. Drag one to move it in time.
- **Checks** stand beside it and run after every change; press one to go to what it is about. Advice on the design never
  stops a build.
- **Authoring page** opens the whole design as one page, to read and to show others.
- **History:** every change is saved at once and is a commit. History shows who made it and restores any version. Deleting
  an Operation moves its folder to `.deleted` in the workspace.

An AI can do any of this too. It is optional, and one you [connect](#connect-an-ai) over MCP, the only way in. It only
**proposes** a change: Show on map draws it dashed, nothing changes until you press Apply, and a proposal made for an
earlier version is refused.

## Comment on the app

Press Comment in the top bar, or the `c` key, and click anything: a point on the map, a row of the deck, a button. Type a
note and press Enter. The notes stay pinned where you put them, can be edited, resolved or deleted, and are kept in
`comments.jsonl` in the workspace folder, one JSON object per line. An agent you [connected](#connect-an-ai) reads them
and replies; to any other assistant, give that path (the list of comments has a Copy path button). Press `c` again to go back to editing.

![A comment pinned on a deadline, and the connected AI's reply in its thread](/docs/screenshots/studio-comment-thread.jpg)

## Connect an AI

The studio has no AI of its own and no chat window. The AI is your own Claude Code, or another program that speaks MCP
(such as Claude Desktop); you talk to it there, and it reaches the studio through the MCP server here:

- It reads the same skills Claude Code follows. The studio's library serves the skills of every installed component,
  each as `skill/<name>/SKILL.md` with its references, and `get_workflow` names the skills of each step: the AI reads
  them before it proposes anything for that step. A skill that should be there and is not is listed as missing.
- It reads your Operations, looks up maps, units and the knowledge records (the toolkit's and the trial records you
  kept), and runs the checks on its ideas.
- It looks at the map, whole or a part, with a grid in the positions the document uses.
- To write an Operation [as code](#an-operation-written-as-code) it needs no checkout: it reads the knowledge records
  whole, the skills, the toolkit's functions and the worked examples (the probes, Open Door and Twin Strike).
- It **proposes** changes, to the document and to the [code](#an-operation-written-as-code) of an Operation that has any.
  Each appears on the studio page with Apply and Discard, marked `ai:mcp`.
- It can propose a new, empty Operation, or a copy of a worked example (`list_examples`, `propose_example`); you create
  it, or not, on the start screen.
- It asks you where the places you name are ("Where is Village E?"); you answer with a click on the map. Places on the
  Map and zones step also lists the names in your design that have no place yet.
- It reads the comments you pin on the page, replies under them, and can mark them resolved.
- It reads what came of a build and of your play: the play sheet, your debrief, what the studio collected, and the
  draft knowledge record of a play (`get_record_draft`), which it may read but only you save. It cannot build or
  install, and it never starts the game.

The studio has no sign-in with a Claude subscription, because Anthropic does not let other apps offer that login without
its approval; with a subscription, let your own Claude app drive the studio this way.

Keep the studio running while the AI works.

**Claude Code, with the plugins.** Installing the `warno-studio` plugin gives Claude Code the MCP server
(`plugin:warno-studio:warno-studio` in `/mcp`, from the plugin's `.mcp.json`), and the `warno-studio` skill says how to
start the studio and which skill does each step. The plugin's server runs `.venv/Scripts/python.exe -m
modkit.studio.mcp_server` in the project folder, so start Claude Code there, after `warno-setup`. It reaches the studio
on the default port, 8765, and takes no `--port`. When your venv is elsewhere or the studio runs on another port, turn
the plugin's server off in `/mcp` and add your own, as below, with `--port N`.

**Any other way**, use the full path to the Python of the venv that holds the install (either install above). **Connect an AI** in the page's top bar gives these
ready to copy, with the port the studio runs on:

- **Claude Desktop:** Settings, Developer, Edit Config. Add this to `claude_desktop_config.json`, then quit and reopen
  the app.

  ```json
  {
    "mcpServers": {
      "warno-studio": {
        "command": "<venv>\\Scripts\\python.exe",
        "args": ["-m", "modkit.studio.mcp_server"]
      }
    }
  }
  ```

- **Claude Code without the plugin's server:**

  ```
  claude mcp add --transport stdio warno-studio -- "<venv>/Scripts/python.exe" -m modkit.studio.mcp_server
  ```

Other MCP hosts take the same command and arguments. If you start the studio with `--port N`, add `"--port", "N"` to the
arguments. The MCP server reaches the studio with the agent's key, which the studio writes at each start to
`%LOCALAPPDATA%\modkit-studio-access\agent-<port>.key` and takes away when it stops; the MCP server reads it at every
call, so a studio started again is reached without restarting your agent. The agent may read, propose, ask and reply;
applying, agreeing to run code, building and installing are yours, on the page ([Who can reach it](#who-can-reach-it)).
What the agent reads goes to the service behind it.

## Build and play

**Build and trial** runs one **trial** after another, and shows the next thing to do:

1. **Build** runs every gate and writes the mod folder. A failure leads to what it is about.
2. **Install**, only when you press it, copies the mod into WARNO's mod folder and switches it on. It lists what it
   wrote and the folder to delete to remove the mod. It installs only the mod folder the studio itself built and checked
   since it started; after a restart, build again.
3. **Play** shows the play sheet: what to look for, in order, with units by their names in the game. Print it, or tick the lines as you see them. You start
   WARNO; the studio never does.
4. **Debrief** takes your answers, line by line. From a reported play, **Draft a record** writes a knowledge record of
   the trial in `warno-record-finding`'s format; mend it, then **Save the record**. It goes into `knowledge/trials/` in
   the workspace folder, never replacing a file, and the studio's search, yours and the agent's, finds it beside the
   toolkit's records. The agent can only read a draft (`get_record_draft`); updating the records it names stays
   `warno-record-finding`'s, in a terminal.
5. **Diagnose** collects what can be read after a bad load or play, with the knowledge records that match. Ask your
   agent to diagnose the trial; its fix arrives as a proposal.

![The debrief of a trial: A knowledge record of this play, its draft open to mend before Save the record](/docs/screenshots/studio-debrief-record.jpg)

*A knowledge record of this play, drafted from a debrief, to mend and save (an example draft: no game was played for it).*

The studio reads a build's outcome as data: rows `{id, ok, message}`, one beside each line the build prints, which
`modkit.ops.build` and the check beside your other mods (`modkit.ops.coinstall`) give in a terminal too. Every step is in the History, and every trial stays readable, in the
Operation's `trials/<n>.json`. You judge the mod: passing gates show that the files are
well formed, not that the Operation plays well.

**The build caveat:** the gates are proven on the game builds in `modkit.core.gamebuild.VERIFIED_BUILDS`. When the
installed one is not among them, the top bar marks **Kit verified**, which names the newest build the kit was played on;
treat every passing check as provisional until the mod has been played on your build.

## An Operation written as code

What the recipe cannot do is written in Python over `modkit.ops`, as the example Twin Strike is. The package is kept in the
Operation's own folder, `code/<package>/`, and `implementation` in the document names it (`kind` `code`, `package`, and
`content` when it has several). It gives `CONTENTS` and `profile()`; its content's `mod_name` and `scenario` must be the
document's `identity.mod_folder` and `identity.scenario`.

**Building such an Operation runs that Operation's code on your computer.** It is a program. Windows confines it, and what
that covers and does not is below; still, build only code you or someone you trust wrote, and read what an AI proposes.

- It runs only when you press Build on the studio's page, in a process of its own, never when an Operation is opened,
  imported or checked or a proposal is applied. Nothing in an Operation's folder runs when it is opened or saved. Built
  from a terminal instead ([without the studio](#an-operation-folder-without-the-studio)), it runs unconfined.
- The studio's git runs nothing an Operation's history names: no hooks, filters, diff programs, aliases or settings of its own.
  A history made elsewhere that sets more than the studio writes is not opened until those settings are removed.
- Build lists the files and asks before it runs new or changed code, whoever changed it. The studio itself takes that
  agreement only from its own page ([who can reach it](#who-can-reach-it)): not from your agent, nor from a web page. What
  runs is those files as they were when you agreed, read once and checked again just before the program starts; a change
  made after that is not run.
- Code reached through a link, a file that also has a name outside the Operation (a hard link), or code that the
  Operation's history does not hold is not built.

| The program | Enforced by Windows |
| --- | --- |
| cannot open your user folder, the extraction, the checkout or other Operations; can read what every program may read (below) | yes: an AppContainer, the sandbox of Store apps |
| has no network, and cannot reach other programs on this computer through it | yes |
| cannot start another program | yes |
| cannot see your screen, keys or clipboard | yes |
| gets none of your environment variables, nor your settings in the registry | yes |
| writes only in its own work folder (and on a drive without permissions, below), which is removed afterwards; if the studio itself is stopped during a build, the folder stays in `modkit-studio` until you delete it | yes |
| ends when the studio does, after 30 minutes at most, with 4 GB of memory at most; is stopped when its log passes 64 MB | yes |

It is **not** kept from these:

- **What it makes comes out.** The mod folder is what you install and may share, and the log is read by you and by your
  agent. It could hide something in either, such as your user name, which is in the path of its folder, or what it can read.
  The studio takes from the mod folder only the kinds of file a mod holds (`.ndf`, `.ini`, `.dat`, `.tgv`, `.csv` and
  pictures), so nothing that runs is installed or shared, and beside it only text, tables and pictures. A build that
  leaves anything else in the mod, a file over 64 MB, or more than 256 MB or 1000 files in all fails, and nothing is
  taken. (Twin Strike's build hands back 15 files, 4.6 MB in all: its mod folder, 5 files and 0.9 MB, which is what
  the Build step counts, and beside it the build's dumps and plain files.)
- **It can lie about its own build.** The gates run in the same program as the code, so code written to deceive could report
  a gate as passed. The check beside your other mods, before an install, runs outside it.
- **It can read the files every program on the computer may read**: Windows' own, the settings for the whole computer, and
  everything under `Program Files` and `Program Files (x86)`. That includes what programs keep beside themselves: for Steam,
  the accounts signed in on this computer, the list of your libraries, and the game itself when it is in Steam's default
  library. Windows grants this to every Store app, and the studio cannot take it away without changing those folders'
  permissions. It can also read and write files on a drive without permissions (exFAT, FAT32), and see the names of other
  programs' pipes. It never reads your user folder, apart from its own work folder. It can use the processor and fill the
  disk while it runs.
- A hole in Windows itself.

For this the studio keeps copies of Python, the kit and the stock data the gates read in
`%LOCALAPPDATA%\modkit-studio`, about 200 MB, made before the first such build; you may delete the folder at any time. The permissions of your own folders
are not changed. If the confinement cannot be set up, the code is not run and the build says so: the studio makes the
process stopped, checks that Windows put it in the container and the job, and only then lets it start. One such build
runs at a time for each Windows user, whichever session started it. On a system other than Windows there is none, and
the question before a build says that too.

The build goes through the same gates, trial, install and report as any other, and a failure in the package names its file
and line. An agent reads the files in `code/`, and no others, and proposes changes to them; nothing is written until you
press Apply.

## The document

`modkit.ops.operation.doc` defines it, the parameters of each recipe and each beat kind included.

| Part | Compiles to |
| --- | --- |
| `identity` | scenario id, mod folder, token prefix, menu order |
| `map` | a stock map `modkit.ops.maps` knows, whole or a cut of it |
| `points`, `zones` | LevelDesign items and their zone files |
| `forces` | units standing on the map from the start |
| `deck` | the Operation's own deck, in pages [[op-exported-deck]]; any card gives it a deployment phase, which needs a player `deploy` zone |
| `arrivals` | where units bought after the launch come in; empty, the map's own entries |
| `flow` | the mission script: the `hold` recipe, with `wave` and `hint` beats |
| `texts` | the dictionaries, US text required |

```python
from modkit.ops.operation import compile
from modkit.ops.operation import doc as opdoc

doc = opdoc.new("Hold the Neck", "Geisa")
for c in compile.check(doc):
    print("ok  " if c.ok else "FAIL", c.id, c.message, c.where or "")
compile.build(doc, "build/studio/hold-the-neck")
```

### An Operation folder without the studio

An Operation's folder (`operation.json`, its package in `code/<package>/` when it is written as code, `workshop/` and
`trials/`) works from a terminal too, with no studio running:

```
python -m modkit.ops.operation check  <folder>          the document's checks, one line each
python -m modkit.ops.operation build  <folder> [--out DIR]
python -m modkit.ops.operation page   <folder> [--out DIR]   the authoring page
python -m modkit.ops.operation sheet  <folder> [--trial N]   the play sheet, as Markdown
python -m modkit.ops.operation record <folder> [N]           a draft knowledge record of trial N's report
```

`build` writes to the folder's name in the build folder unless `--out` names another. **An Operation written as code
builds unconfined there:** its package runs as your user, with nothing around it, as an example's `build.py` does, and
the command prints a line saying so. Only the studio's Build confines it.

## Languages

The page is in English and Simplified Chinese: the list in the top bar switches, and this browser remembers it. It opens in
the browser's language when there is one. Units and nations are named as the game names them in that language,
read from your install; its Chinese keeps the units' English names and translates the nations'.

**The Chinese has not been reviewed by a native reader.** Its game terms follow the game's own labels and the
`warno-localization` skill; everything else is the studio's own wording. Corrections are welcome in `web/i18n/*zh-Hans.json`.

![The Presentation step with the page in Simplified Chinese](/docs/screenshots/studio-presentation-zh.jpg)

These stay in English: what the gates of `warno-core` and `warno-ops` print, errors of Python, git and Windows, your AI's
words, the knowledge records, and what you wrote yourself. An entry of the history keeps the language it was made in.
The Ship step's checks of the Workshop item are translated: the studio sends each by its id in
`modkit.core.workshop.PROBLEMS`, and the page shows `workshop.<id>` of `server.<language>.json`.

To add a language, say French:

1. Copy `web/i18n/en.json` and `server.en.json` to `fr.json` and `server.fr.json` and translate the values. Keep the keys and
   every `{name}`. A text with `one` and `other` takes the plural forms that language has in `Intl.PluralRules`.
2. Add it to `LANGUAGES` in `web/js/i18n.js`, with its own name for itself and its game code (`warno-localization` lists them).
3. Run the tests: they fail on a missing key or value. Then look at every step of the page at 820 and 1280 px.

## Limits

- The player is NATO, on a clone of the stock challenge the examples start from.
- A starting unit stands on its own: a carrier is a row of its own. A wave's riflemen do ride in their `transport`.
- A rebuild clears its previous output only inside the toolkit's build folder (`modkit.core.paths.build_root`).

## Develop

`tests/mock_api.py` serves the whole page with invented data, the trial loop included, for work on the UI without a game
install. `web/STYLE.md` is the guide to its look. MCP is the only way an AI connects (`mcp_server`; the words it is
given are in `agent_text`). The page is plain JavaScript modules: no build step.
