# Your first Operation in the Studio, with an AI beside you

A walk-through, from an empty Operation to a built mod and its first trial. The [README](README.md) is the reference:
this guide links to it rather than repeating it. The modder plays the game; Claude never launches or drives WARNO.

The Studio has no AI of its own. Your AI is your own Claude Code, or another program that speaks MCP, and it follows the
same skills Claude Code follows in a terminal: each step below names them.

```mermaid
flowchart LR
    you([You, on the page]) -- Apply / Discard<br/>comments, clicks, Build --> studio[(WARNO Studio<br/>operation.json, git history)]
    ai([Your AI, in its own program]) -- MCP tools:<br/>read, check, propose, reply --> studio
    studio -- gates --> mod[/built mod/]
    mod -- you install and play --> game{{WARNO}}
    game -- your debrief --> studio
```

## What is proven, and what is not

| | State |
| --- | --- |
| Operations made in the Studio | built, and passing every gate; **none has been played** |
| Game build | the kit's `VERIFIED_BUILDS` (`modkit.core.gamebuild`) lists **201602, 210942, 211352**. On any other build a passing gate is not trusted until a mod has been played clean on it; the top bar says so ([the build caveat](README.md#build-and-play)) |
| The MCP server | used by headless agents in [two blind trials](trials.md); **no person has yet run it from Claude Desktop or Claude Code** |
| The Chinese page | **not reviewed by a native reader** ([Languages](README.md#languages)) |
| Confining an Operation's own code | **Windows only**; on another system nothing confines it |

## Before you start

| Step | Where |
| --- | --- |
| 1. Install and start the Studio | [README, Start](README.md#start): `.venv/Scripts/python -m modkit.studio`, or ask Claude Code (`warno-studio`); it opens its page with a key that is new at each start, and prints the address |
| 2. Point it at your install | the `warno-setup` skill; until then the Studio starts and says what is missing |
| 3. Connect your AI | Claude Code with the `warno-studio` plugin, started in your project folder, has the Studio's MCP server already (`/mcp`). For anything else, [README, Connect an AI](README.md#connect-an-ai); **Connect an AI** in the top bar gives the configuration ready to copy |
| 4. Check it is connected | ask your AI to list your Operations (`list_operations`); the top bar then says **AI connected** |

The Studio must stay running while the AI works: the MCP server holds no data, and only forwards to the Studio on your
own computer, with a key of its own that the Studio writes at each start. That key lets the AI read, propose, ask and
reply, never apply, build or install: those are yours, on the page. If you start the Studio with `--port N`, the MCP
server needs `--port N` too. The plugin's server always uses the default port, so for another one turn it off in `/mcp`
and add your own ([README, Connect an AI](README.md#connect-an-ai)).

![The top bar says AI connected; Connect an AI names the agent that used the Studio in the last few minutes](/docs/screenshots/studio-ai-connected.jpg)

## How you and the AI work together

```mermaid
sequenceDiagram
    participant Y as You (page)
    participant S as Studio
    participant A as AI (MCP)
    Y->>S: pin a comment (c key, click, type, Enter)
    A->>S: list_comments(status: open)
    A->>S: get_operation, run_checks(patch)
    A->>S: propose_change / propose_code
    A->>S: reply_to_comment ("proposed: ...")
    S-->>Y: a notice: a proposal has come
    Y->>S: Show on map, read it, Apply or Discard
    A->>S: wait_for_modder, then history
```

- **Proposals.** The AI never changes anything itself. A proposal appears on the page with Apply and Discard, marked
  `ai:mcp`; Show on map draws it dashed. One made for an earlier version of the Operation is stale: discard it and ask
  again. An applied proposal is a commit in History like any change of yours, and History restores any version.
- **Comments.** Press Comment in the top bar, or `c`, and click what you mean: a place on the map, a row, a button. Your AI
  reads the open ones, answers by a proposal or a reply, and resolves a comment only when you say it is settled or its
  change is in the history ([README, Comment on the app](README.md#comment-on-the-app)).
- **Last seen.** Every call the AI makes carries its program's name. The top bar says **AI connected** when an agent has
  called in the last five minutes, and says when it was last seen. The Studio keeps this in memory only: after a restart no
  agent has been seen until it calls again.
- **Waiting.** After it proposes or asks, the AI calls `wait_for_modder`, which returns when you have applied or discarded a
  proposal, finished a build, reported a play, written a comment or answered its questions about places.
- **Where to start.** `get_workflow` gives the eight steps below, each `empty`, `started`, `ready` or `problems`, with
  the reason and the skills that say how it is done. The AI is told to work on the first step that is not ready, unless
  you ask for another, and to read that step's skills (`read_library` on `skill/<name>/SKILL.md`) before it proposes
  anything for it. The page shows each step's skills too.

![A comment pinned on the counter-attack's deadline, and the AI's answer in its thread](/docs/screenshots/studio-comment-thread.jpg)

*A comment you pinned on a deadline, and the AI's reply: it proposed a change rather than make one.*

## The eight steps

```mermaid
flowchart LR
    B[Brief] --> M[Map and zones] --> P[Phases and objectives] --> F[Forces and deck]
    F --> T[Presentation] --> I[Implementation] --> X[Build and trial] --> S[Ship]
    X -. debrief, diagnose, fix .-> I
```

Nothing forces the order. Each step's tab shows how far it is and why, and the line under the steps names the skills
of the open one ([picture](/docs/screenshots/studio-step-skills.jpg)); "done" below is the state the page shows as
**ready**. The AI tools that read (`get_operation`, `get_checks`, `run_checks`, `history`, `list_proposals`) serve every
step and are not repeated.

### 1. Brief

| | |
| --- | --- |
| You | write what the Operation is for: intent, goals, non-goals, anti-goals, risks. Put your numbers here: phases, deadlines, points, sizes of forces |
| AI | `get_workflow`, `get_operation`, `propose_change` on `/brief`; it asks you what it does not know |
| Skills | `warno-new-operation`, `warno-stock-precedent` |
| Done | the intent and at least one goal |
| Stumbling block | a brief in words only. What the AI is not told, it chooses itself; in the trials a starting economy left out of the brief came back different every run |

![Step 1, Brief: intent, goals, non-goals, anti-goals and risks of a demo Operation](/docs/screenshots/studio-brief.jpg)

### 2. Map and zones

| | |
| --- | --- |
| You | choose the playable area (a cut from the list, or the whole map), draw zones and points, set arrivals, and draw the plan phase by phase. **Answer the AI's questions about places with a click on the map** |
| AI | `list_maps`, `view_map` (whole or a part, `roads` or `satellite`, with draft points and rings to try a place before proposing it), `ask_for_places` then `wait_for_modder`, `propose_change` on `/map`, `/points`, `/zones`, `/arrivals` |
| Skills | `warno-new-operation`, `warno-stock-precedent` |
| Done | at least one zone, or a cut of the map |
| Stumbling block | a place you named but never showed. The AI is told never to guess one and to ask for all of them at once; **Places** on this step lists the names in your design that have no place yet. Answer each, or say it is not on this map |

| | |
| --- | --- |
| ![Step 2, Map and zones: the playable area, zones, points, arrivals and an arrow of the plan over the map picture](/docs/screenshots/studio-map.jpg) | ![Playable area: the areas that can be cut out of the map, each with its size and place](/docs/screenshots/studio-playable-area.jpg) |
| The design over the game's map picture | Playable area: choose a cut from the list or on the map |

The areas follow the layout of the map that the Operation names (`map.layout`). A new Operation on Twin Cities plays
on the whole map and can be cut anywhere on it; an Operation made before keeps the small part that Twin Strike plays
on. No cut of Twin Cities' whole map has been played yet: the first is a probe for the modder to play.

Without the map picture (the Picture layer off, or no install the Studio can read) the map is a grid with its
coordinates ([picture](/docs/screenshots/studio-map-no-picture.jpg)).

*Map imagery, unit pictures and names from WARNO, (c) Eugen Systems, shown only to illustrate the tool; not affiliated
with or endorsed by Eugen Systems.*

### 3. Phases and objectives

| | |
| --- | --- |
| You | the phases, what ends each and its deadline; objectives, endings, difficulty and economy. The bar under the map steps through the phases |
| AI | `propose_change` on `/phases`, `/objectives`, `/endings`, `/marks`, `/difficulty`, `/economy`, after `run_checks` on the same patch |
| Skills | `warno-op-storyboard` |
| Done | at least one phase, one objective and one ending |
| Stumbling block | applying a proposal unread. Open it first: its phases and the changed lines are shown before Apply. Advice on the design never stops a build |

![Step 3, Phases and objectives: a proposal from the AI, opened to show each line it changes, struck through and new](/docs/screenshots/studio-proposal.jpg)

### 4. Forces and deck

| | |
| --- | --- |
| You | who stands on the map from the start, the deck (count, transport, experience, page), and the design's order of battle. Choose a unit by side, nation, division and kind, or by name |
| AI | `search_units` (`side`, `nation`, `division`, `category`, or a name), `propose_change` on `/forces` and `/deck`; after a good build, `get_pipeline` gives the units and decks read from the mod itself |
| Skills | `warno-new-operation` |
| Done | any deck card, starting unit, unit placed in the plan, or order of battle. After a build the step reads from the mod instead |
| Stumbling block | trusting the gates here. **No gate checks that every unit of your design reached the mod.** After each build, compare your design with **In the built mod** on this step; a blind trial found missing units only that way ([trials](trials.md)) |

| | |
| --- | --- |
| ![Step 4, Forces and deck: starting units with their pictures, names, counts and spawn points](/docs/screenshots/studio-forces.jpg) | ![The unit chooser: search by name, filter by side, nation and kind, with cost and the divisions that field the unit](/docs/screenshots/studio-unit-chooser.jpg) |
| Starting units, by the names and pictures the game gives them | The unit chooser |

*Unit pictures and names from WARNO, (c) Eugen Systems, shown only to illustrate the tool.*

### 5. Presentation

| | |
| --- | --- |
| You | every text, in every language the mod has. US English is required |
| AI | `propose_change` on `/texts` and `/page`; the checks that come back with a proposal flag a character the game's font may lack, a token the game cannot name, a lost placeholder. Titles too long wait for the build |
| Skills | `warno-localization` |
| Done | texts written, none missing in any language |
| Stumbling block | an Operation written as code keeps the texts a new Operation starts with: the step says so, and the mod's texts are its package's own. For another language, see the `warno-localization` skill |

![Step 5, Presentation, with the page in Simplified Chinese: each text in US English and Simplified Chinese](/docs/screenshots/studio-presentation-zh.jpg)

### 6. Implementation

```mermaid
flowchart TD
    Q{Can the hold recipe do it?<br/>hold, waves, messages} -- yes --> R[recipe: edited on the page<br/>and in the flow strip]
    Q -- no: phases that wait for an event,<br/>zones that change hands, a choice,<br/>hidden units, several endings --> C[code: a Python package<br/>over modkit.ops in code/]
```

| | |
| --- | --- |
| You | pick the recipe, or let the AI write the mission [as code](README.md#an-operation-written-as-code). Read what it proposes: on the page you see the lines that change |
| AI | for code: `list_library`, `read_library`, `search_library` (the skills of every installed component, the toolkit's functions, the worked examples), `search_knowledge`, `read_knowledge`, then `list_code`, `read_code`, `propose_code`. The checks on a code proposal read the code without running it |
| Skills | `warno-new-operation`, `warno-stock-precedent` |
| Done | the recipe chosen, or a package named |
| Stumbling block | code that reads `operation.json`: a build does not give it the document, so the values and texts it needs belong in the package. The AI is told so; a trial build still failed on it once |

![Step 6, Implementation: Code chosen, the package the AI writes, and what it must provide](/docs/screenshots/studio-implementation.jpg)

### 7. Build and trial

```mermaid
flowchart LR
    b[Build<br/>every gate] --> i[Install<br/>only when you press it] --> p[Play<br/>the play sheet; you start WARNO]
    p --> d[Debrief<br/>line by line] --> g[Diagnose<br/>what can be read after a bad load or play]
    g --> f[AI proposes a fix] --> b
    b -. a gate fails .-> f
```

| | |
| --- | --- |
| You | press Build, Install, play, debrief; press Diagnose after a bad load or play. After a debrief, Draft a record, mend it and Save the record: it is kept in the workspace's `knowledge/trials/`, where the search finds it. The [README](README.md#build-and-play) says what each step does |
| AI | `wait_for_modder`, `get_pipeline` (what failed, by gate), `get_play_sheet`, `get_debrief`, `get_diagnostics`, then a fix as `propose_change` or `propose_code`. It reads the draft record (`get_record_draft`) and may suggest changes to it, but cannot save it. It cannot build, install or start the game |
| Skills | `warno-gates`, `warno-probe-and-playtest`, `warno-launch-triage`, `warno-record-finding` |
| Done | a trial played to its end, by your debrief |
| Stumbling block | reading passing gates as a mod that plays. The gates show that the files are well formed, not that the Operation plays well, and on a game build outside `VERIFIED_BUILDS` they are provisional |

**Before a build runs an Operation's own code** the Studio lists the files and asks, whenever the code is new or has
changed since you last agreed, whoever changed it. Run it only if you trust who wrote it or have read it. On Windows the
code runs confined; what that covers, and what it does not (it can still read what every program may read, such as
Program Files with Steam's files and a game in Steam's default library, hide anything in the mod's data files and its
log, and claim a check passed), is in [the README](README.md#an-operation-written-as-code). On any other system nothing confines
it, and the question says so.

![Step 7: before building, the Studio lists the Operation's code file and asks; under it, a trial whose build failed and why](/docs/screenshots/studio-build-consent.jpg)

*The question before a build runs new code, and a failed trial build: the failing gate names what to do.*

![Step 7, the debrief: A knowledge record of this play, with its draft open to mend before Save the record](/docs/screenshots/studio-debrief-record.jpg)

*After a debrief: the draft record of the trial, to mend and save (an example draft: no game was played for it).*

### 8. Ship

| | |
| --- | --- |
| You | what the `warno-ship` skill asks for before an upload: a build played to its end, `workshop/item.toml` in the Operation's folder, the item's page, its main image, the change note. The item is checked as `modkit.core.workshop.validate` checks it (title length, description size, preview, placeholders, gallery), each problem on the row it is about; an ID of 0 is no problem before the first upload |
| AI | `get_workflow` reports what is there and what is missing; there is no upload tool |
| Skills | `warno-ship` |
| Done | everything on the list there |
| Stumbling block | `workshop/item.toml` is not made on the page: the `warno-ship` skill makes it. The Studio uploads nothing |

## Language

The list in the top bar switches the page between English and Simplified Chinese ([README, Languages](README.md#languages)).
The Chinese is not reviewed by a native reader. Your AI's words, the gates' messages and the knowledge records stay in
English.

## When something goes wrong

| Symptom | First move |
| --- | --- |
| The AI says the Studio is not running | start it, and check the `--port` matches (the plugin's server knows only the default port) |
| `warno-studio` shows as failed in `/mcp` | Claude Code was started outside the folder that holds `.venv`, or `warno-setup` has not run: fix that, then Reconnect |
| The AI's tool says the running Studio lacks a feature | the Studio is older than the MCP server: update and restart it |
| A proposal cannot be applied | it is stale: discard it and ask the AI to read the Operation again |
| A build stops at a gate | Build and trial names the fault; ask the AI to read `get_pipeline` and propose a fix |
| The game fails to load or a beat never happens | debrief it, press Diagnose, then the `warno-launch-triage` skill |
