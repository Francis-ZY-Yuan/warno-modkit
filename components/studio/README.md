# WARNO Studio

A local web app to make scripted Operations: the real map in the centre, the deck, texts and flow beside it. It edits
one document, `operation.json`, and compiles it into the same `modkit.ops` objects the Python examples build, so the
build driver and every gate run unchanged underneath. It never launches WARNO.

It reads the map pictures and the unit database from your own install and ships none.

## Start

You need Windows, WARNO, [git](https://git-scm.com) (each Operation's history is a git repository) and Python 3.14.
From a checkout of this repository:

```
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install -e components/core -e components/ops -e components/studio
.venv/Scripts/python -m modkit.studio
```

The `warno-setup` skill points the toolkit at your install; until then the studio starts, and says what is missing.
It opens http://127.0.0.1:8765/ in your browser (`--port N`, `--no-browser`), answers only to your own computer, and
stops with Ctrl+C. The first checks after a start take about half a minute, because they survey the stock files; you
can edit meanwhile.

Your Operations are in the `studio` folder beside the toolkit's build folder, or in `warno-studio` beside the checkout
when the build folder is inside one; the terminal prints which. Set `MODKIT_STUDIO_HOME` to choose another folder,
outside the checkout.

## What you edit, and what the AI does

| By hand | Through the AI (or in `operation.json`) |
| --- | --- |
| points and zones on the map; starting forces; the deck and its pages; every text, in any language; the Operation's name | the recipe and its settings, waves and hints, arrivals, a cut of the map |

Every change is saved at once and is a commit: History shows who made it and restores any version. Deleting an
Operation moves its folder to `.deleted` in the workspace.

The AI is optional. It reads the Operation, looks up units and the toolkit's knowledge records, runs the checks on its
idea, and then **proposes** a change. Show on map draws it dashed; nothing changes until you press Apply, and a proposal
made for an earlier version is refused. What you write to it and the Operation go to the provider you choose.

## Comment on the app

Press Comment in the top bar, or the `c` key, and click anything: a point on the map, a row of the deck, a button. Type a
note and press Enter. The notes stay pinned where you put them, can be edited, resolved or deleted, and are kept in
`comments.jsonl` in the workspace folder, one JSON object per line: give that path to an assistant, and it can read what
you said about what. The list of comments has a Copy path button. Press `c` again to go back to editing.

## Add an AI

Press AI settings (top right), then Add. Any server that speaks one of two formats will do:

| | Type | Model | Address | Key |
| --- | --- | --- | --- | --- |
| Anthropic | Anthropic | a model's id | leave empty | your API key |
| OpenAI | OpenAI-compatible | a model's id | leave empty | your API key |
| Another service | OpenAI-compatible | its model's id | its address, usually ending in `/v1` | your API key |
| Ollama, on your computer | OpenAI-compatible | a model you pulled | `http://127.0.0.1:11434/v1` | none |

For Ollama, pull a model that supports tool calls (`ollama pull <model>`) and give it a context window large enough for
the whole Operation; a small one forgets the document halfway. Keys are kept in `providers.json` in your user
configuration folder (or in `MODKIT_STUDIO_HOME`) as plain text, and the page never shows them again. A key can also
come from the environment: `MODKIT_STUDIO_KEY_<NAME>`.

## Use Claude Desktop, Claude Code or another agent

An agent you already have can work on your Operations through MCP. It reads them, looks things up, runs the checks and
proposes; each proposal appears on the studio page with Apply and Discard, marked `ai:mcp`, and only you can apply it.
The studio has no sign-in with a Claude subscription, because Anthropic does not let other apps offer that login without
its approval; with a subscription, let your own Claude app drive the studio this way.

Keep the studio running, and use the full path to the Python of your checkout's `.venv`:

- **Claude Desktop:** Settings, Developer, Edit Config. Add this to `claude_desktop_config.json`, then quit and reopen
  the app.

  ```json
  {
    "mcpServers": {
      "warno-studio": {
        "command": "<checkout>\\.venv\\Scripts\\python.exe",
        "args": ["-m", "modkit.studio.mcp_server"]
      }
    }
  }
  ```

- **Claude Code:**

  ```
  claude mcp add --transport stdio warno-studio -- "<checkout>/.venv/Scripts/python.exe" -m modkit.studio.mcp_server
  ```

Other MCP hosts take the same command and arguments. If you start the studio with `--port N`, add `"--port", "N"` to the
arguments. What the agent reads goes to the service behind it.

## Build and play

Build runs every gate and writes the mod folder; it does not install it, and the studio never starts the game. You play
it and judge it: passing gates show that the files are well formed, not that the Operation plays well.

**The build caveat:** the gates are proven on the game builds in `modkit.core.gamebuild.VERIFIED_BUILDS`. When the
installed one is not among them, the top bar says "Game build ... not verified"; treat every passing check as
provisional until the mod has been played on that build.

## The document

`modkit.studio.opdoc` defines it, the parameters of each recipe and each beat kind included.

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
from modkit.studio import compile, opdoc

doc = opdoc.new("Hold the Neck", "Geisa")
for c in compile.check(doc):
    print("ok  " if c.ok else "FAIL", c.id, c.message, c.where or "")
compile.build(doc, "build/studio/hold-the-neck")
```

## Limits

- The player is NATO, on a clone of the stock challenge the examples start from.
- A starting unit stands on its own: a carrier is a row of its own. A wave's riflemen do ride in their `transport`.
- A rebuild clears its previous output only inside the toolkit's build folder (`modkit.core.paths.build_root`).

## Develop

`tests/mock_api.py` serves the page with invented data, for work on the UI without a game install. `tests/stub_ai.py` is
a scripted AI on your own computer, for the whole AI path without a key. The page is plain JavaScript modules: no build
step.
