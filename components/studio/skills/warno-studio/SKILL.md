---
name: warno-studio
description: Use when the modder wants to make or edit a WARNO Operation in WARNO Studio (the local web page), start the Studio, or connect this Claude Code session to it, or when a Studio step needs the skill that does it.
---

# WARNO Studio

## Overview

WARNO Studio is the same suite of skills on a second interface: a local web page that edits an Operation as one
document, with the toolkit's builds and gates underneath. Each of its eight steps is done by the skills below; the
page shows the map, the units and the texts, and every change is a commit. `python` is your venv's interpreter
(`warno-setup`). `${CLAUDE_PLUGIN_ROOT}` is this plugin's folder, two levels above this skill's base directory.

**Studio or terminal.** Use the Studio when the modder wants to see and click: zones and points on the real map, units
chosen by their pictures, a proposal read line by line before Apply, Build, Install and Debrief as buttons. Stay in the
terminal for what the page does not do: the worked examples' `build.py`, a new gate or component, stock surveys,
recording a finding, the share installer and the upload. The rules are the same in both: they are the skills'.

## Start it

1. `warno-setup` installs the Studio with the other packages (step 2), and points it at the install.
2. From the project folder: `python -m modkit.studio` (`--port N`, `--no-browser`). It opens the page with a key that is
   new at each start, prints the address, and stops with Ctrl+C. Keep it running while you work.

What it needs, where it keeps the Operations, and who can reach it:
`${CLAUDE_PLUGIN_ROOT}/README.md` (Start). A first Operation, step by step: `${CLAUDE_PLUGIN_ROOT}/guide.md`.

## Connect this session

Installing `warno-studio` gives Claude Code its MCP server, `plugin:warno-studio:warno-studio` in `/mcp`. It runs
`.venv/Scripts/python.exe -m modkit.studio.mcp_server` from the project folder, so start Claude Code there, after
`warno-setup`. Without that venv it shows as failed and nothing else is affected: set the venv up, then Reconnect in
`/mcp`. Its first start can take half a minute.

- **Venv elsewhere, or the Studio on another port:** turn the plugin's server off in `/mcp`, and register your own with
  `claude mcp add`, as in `${CLAUDE_PLUGIN_ROOT}/README.md` (Connect an AI), adding `--port N`.
- The server holds no data. It reaches the running Studio with the agent's key, read at every call, so a Studio started
  again needs no reconnect. "Not running" from a tool means: ask the modder to start it.

## The Studio's AI only proposes

Every change you make through its tools is a proposal, shown on the page with Apply and Discard. You cannot apply one,
agree to run an Operation's code, build, install or start WARNO: the modder does those on the page, and plays. A
proposal made for an earlier version is refused: read the Operation again and propose anew.

## Each step and its skills

| Studio step | Skills |
| --- | --- |
| Before the first | `warno-setup` |
| Brief; Map and zones | `warno-new-operation`, `warno-stock-precedent` |
| Phases and objectives | `warno-op-storyboard` |
| Forces and deck | `warno-new-operation` |
| Presentation | `warno-localization` |
| Implementation | `warno-new-operation`, `warno-stock-precedent` |
| Build and trial | `warno-gates`, `warno-probe-and-playtest`, `warno-launch-triage`, `warno-record-finding` |
| Ship | `warno-ship` |

Follow the step's skill for what to decide and what to check; the step's page and tools are only where it is done.

## Common mistakes

| Mistake | Fix |
| --- | --- |
| Claude Code started outside the project folder | The server finds no venv: start it in the folder that holds `.venv` |
| Two `warno-studio` servers, the plugin's and one added by hand | Turn one off in `/mcp` |
| Reading passing gates as a mod that plays | Only a play shows that (`warno-probe-and-playtest`) |
