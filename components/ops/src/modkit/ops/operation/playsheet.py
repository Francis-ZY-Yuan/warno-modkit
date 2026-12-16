"""The play sheet of an Operation, made from its document: what to look at in one run, in order, and what each sight
means, decided before the play [[debrief-by-what-the-map-shows]].

``play_sheet`` gives the lines as data, which the modder's report answers one by one; ``sheet_markdown`` the page to
read beside the game, in the shape of the ``warno-probe-and-playtest`` skill's template.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from modkit.ops.operation.doc import DIALOG_DICT, LOC_DICT, MENU_DICT, pointer

GROUPS = {"load": "Does it load", "deployment": "Deployment", "start": "At the start", "objective": "The objective",
          "beat": "What happens, in order", "ending": "How it ends"}
_MARKS = re.compile(r"\{[A-Za-z][\w-]*:([^{}]*)\}|\*\*(.+?)\*\*")
LATE_S = 60     # how long after its time a beat counts as missing


def clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02d}"


def _ids(rows: Iterable[dict]) -> list[str]:
    """The units that ``_units`` names, each once."""
    return list(dict.fromkeys(r[k] for r in rows for k in ("unit", "transport") if r.get(k)))


def _units(rows: Iterable[dict]) -> str:
    return ", ".join(f"{r.get('count', 1)}× {r.get('unit', '?')}"
                     + (f" in {r['transport']}" if r.get("transport") else "") for r in rows) or "no units"


class _Sheet:
    """The lines as they are added, over the document's texts and place names."""

    def __init__(self, doc: dict):
        self.doc, self.lines = doc, []
        self.places = {p["id"]: p.get("label") or p["id"] for p in doc.get("points", [])}

    def add(self, id_: str, group: str, at_s: float | None, title: str, watch: str, readings: list[str],
            where: str | None, units: Iterable[dict] = ()) -> None:
        self.lines.append({"id": id_, "group": group, "at_s": at_s, "title": title, "watch": watch,
                           "readings": readings, "where": where, "units": _ids(units)})

    def text(self, dictionary: str, token: Any) -> str:
        """What a token reads in the game, in English; the token itself when it has no text."""
        return self.doc.get("texts", {}).get(dictionary, {}).get(token, {}).get("US") or str(token)

    def hint(self, token: Any) -> str:
        return f" A hint reads “{self.text(LOC_DICT, token)}”." if token else ""

    def place(self, point: Any) -> str:
        return self.places.get(point, str(point))


def play_sheet(doc: dict) -> dict:
    """``{title, mod_folder, clock, lines}`` of a document (``opdoc.to_json``'s form) that passes its checks. A line is
    ``{id, group, at_s, title, watch, readings, where, units}``: ``at_s`` is null for a line with no set time, ``where``
    the JSON pointer it comes from, ``units`` the unit ids that ``watch`` has, for whoever shows their names. A recipe or a beat this does not know still gets a line, in general words. An Operation
    written as code has its lines from the design, since the document does not say what its script does."""
    if doc.get("implementation", {}).get("kind") == "code":
        return _design_sheet(doc)
    identity, flow, deck = doc["identity"], doc["flow"], doc.get("deck", [])
    params, prefix, sheet = flow.get("params", {}), identity["prefix"], _Sheet(doc)
    name_token, intro = f"{prefix}_name", params.get("intro") or f"{prefix}_intro"
    title = doc.get("texts", {}).get(MENU_DICT, {}).get(name_token, {}).get("US") or identity["name"]

    sheet.add("menu", "load", None, "The Operations menu", f"The menu shows “{title}”, with its own texts.",
              ["It is missing: the mod is off, or its menu entry was not read [[operation-menu-registration]].",
               "It asks to relaunch the game: a Gameplay mod is on. Don't accept; switch that mod off "
               "[[gameplay-mod-relaunch]]."], pointer("texts", MENU_DICT, name_token))
    sheet.add("intro", "load", None, "The first dialog",
              f"The battle loads and a dialog reads “{sheet.text(DIALOG_DICT, intro)}”.",
              ["An error box instead: copy its text, word for word, into the report.",
               "The map loads but no dialog comes: the script did not start."], pointer("texts", DIALOG_DICT, intro))
    if deck:
        sheet.add("deployment", "deployment", None, "The deployment phase",
                  f"The buy menu holds your cards: {_units(deck)}.{sheet.hint(params.get('deploy_hint'))}",
                  ["A card is missing or empty: note which one.", "You cannot place units: note where you tried."],
                  pointer("deck"), deck)
        sheet.add("arrivals", "deployment", None, "Bought units arrive",
                  "Buy one cheap unit after the launch and watch where it comes in.",
                  ["It never comes, or comes in somewhere it should not: note where."], pointer("arrivals"))
    for side, whose in (("player", "Your units"), ("enemy", "Enemy units")):
        if rows := doc.get("forces", {}).get(side):
            at = ", ".join(dict.fromkeys(sheet.place(r["spawn"]) for r in rows))
            sheet.add(f"forces-{side}", "start", 0, f"{whose} at the start", f"{_units(rows)}, at {at}.",
                      ["A unit is missing, in the wrong place or on the wrong side: note which."],
                      pointer("forces", side), rows)

    hold = flow.get("recipe") == "hold"
    runs = f", and its clock runs down from {clock(params['hold_s'])}" if hold else ""
    objective = sheet.text(LOC_DICT, params.get("objective") or f"{prefix}_obj")
    sheet.add("objective", "objective", 0, "The objective", f"The objective panel shows “{objective}”{runs}.",
              ["No row, or a row of odd letters: its text was not found.",
               "The clock stands still: the script waits for something before it."], pointer("flow", "params"))
    for i, beat in sorted(enumerate(flow.get("beats", [])), key=lambda b: (b[1]["at_s"], b[0])):
        _beat(sheet, beat, i, params)
    if hold:
        sheet.add("end-win", "ending", params["hold_s"], "Victory",
                  f"You still have a unit when the clock runs out (the place to hold is {sheet.place(params['hold_at'])})"
                  ": the end screen says you won.",
                  ["The clock reaches zero and nothing happens: note it.", "The end screen says you lost: note it."],
                  pointer("flow", "params", "hold_s"))
        sheet.add("end-loss", "ending", None, "Defeat",
                  "All your units are lost: the end screen says you lost. It takes a second, short run; “didn't watch” "
                  "is a fine answer.", ["Your last unit dies and the battle goes on: note it."],
                  pointer("flow", "params"))
    else:
        sheet.add("end", "ending", None, "The ending", "The battle ends with an end screen.",
                  ["It never ends: note what you had done."], pointer("flow"))
    return {"title": title, "mod_folder": identity["mod_folder"],
            "clock": "Launch battle" if deck else "the start of the mission, once the first dialog is closed",
            "lines": sheet.lines}


def _plain(text: str) -> str:
    """The design's prose without its marks, ``{style:words}`` and ``**words**``."""
    while (bare := _MARKS.sub(lambda m: m[1] or m[2], text)) != text:
        text = bare
    return text.strip()


def _sentences(*parts: str) -> str:
    return " ".join(p if p[-1] in ".!?:" else f"{p}." for p in map(_plain, parts) if p)


def _design_sheet(doc: dict) -> dict:
    """The play sheet of an Operation written as code: a line for each phase, objective and ending."""
    identity, sheet = doc["identity"], _Sheet(doc)
    title = identity["name"]
    sheet.add("menu", "load", None, "The Operations menu", f"The menu shows the Operation (“{title}” in its design), with "
              "its own texts.",
              ["It is missing: the mod is off, or its menu entry was not read [[operation-menu-registration]].",
               "It asks to relaunch the game: a Gameplay mod is on. Don't accept; switch that mod off "
               "[[gameplay-mod-relaunch]]."], pointer("identity", "name"))
    sheet.add("intro", "load", None, "The battle starts", "The battle loads and the mission says what to do.",
              ["An error box instead: copy its text, word for word, into the report.",
               "The map loads but nothing follows: the script did not start."], None)
    used: set[str] = set()

    def add(kind: str, group: str, k: int, field: str, title: str, watch: str, readings: list[str]) -> None:
        id_ = f"{kind}-{doc[field][k]['id']}"
        while id_ in used:      # an id used twice is only advice on the design, and a report answers line by line
            id_ += f"-{k + 1}"
        used.add(id_)
        sheet.add(id_, group, None, title, watch, readings, pointer(field, k))

    for k, o in enumerate(doc.get("objectives", [])):
        fails = f"It fails when: {o['fails_when']}" if o.get("fails_when") else ""
        add("objective", "objective", k, "objectives", f"Objective {o['id']}",
            _sentences(o.get("text", ""), o.get("counter", ""), fails) or "The objective panel shows it.",
            ["It never shows, or its text is odd letters: note which.", "It is done or failed when it should not be: "
             "note what had happened."])
    for k, p in enumerate(doc.get("phases", [])):
        ends = f"It ends when: {p['ends_when']}" if p.get("ends_when") else ""
        late = f"If you do nothing: {p['deadline']}" if p.get("deadline") else ""
        add("phase", "beat", k, "phases", _plain(p.get("name") or f"Phase {p['id']}"),
            _sentences(p.get("summary", ""), ends, late) or "The phase begins, and ends.",
            ["It never begins, or never ends: note what you had done, and whether anything later still comes "
             "[[one-stall-hides-the-rest]]."])
    for k, e in enumerate(doc.get("endings", [])):
        result = "Victory" if e["kind"] == "win" else "Defeat"
        add("ending", "ending", k, "endings", _plain(e.get("grade") or result),
            _sentences(e.get("when", ""), e.get("text", ""), f"The end screen says {result.lower()}"),
            ["Its time comes and the battle goes on: note it.", "One run shows one ending; “didn't watch” is a fine "
             "answer for the others."])
    if not doc.get("endings"):
        sheet.add("end", "ending", None, "The ending", "The battle ends with an end screen.",
                  ["It never ends: note what you had done."], pointer("endings"))
    return {"title": title, "mod_folder": identity["mod_folder"], "clock": "the start of the battle",
            "lines": sheet.lines}


def _beat(sheet: _Sheet, beat: dict, index: int, recipe: dict) -> None:
    kind, p, title = beat["kind"], beat.get("params", {}), beat.get("label") or beat["id"]
    readings = [f"Nothing by {clock(beat['at_s'] + LATE_S)}: note whether later beats still come "
                "[[one-stall-hides-the-rest]]."]
    if kind == "wave":
        stops = ", then ".join(sheet.place(r) for r in p.get("route") or [recipe.get("hold_at")])
        whose = "Friendly" if p.get("side") == "ally" else "Enemy"
        watch = f"{whose} units appear at {sheet.place(p['spawn'])}: {_units(p['units'])}. They drive to {stops}." \
                f"{sheet.hint(p.get('hint'))}"
        readings += ["They appear but stand still, or stop on the way: note where.",
                     "They reach the end and stand idle: note it [[wave-ends-with-attack]]."]
    elif kind == "hint":
        watch = sheet.hint(p["text"]).strip()
    else:
        watch = f"{title} happens ({kind}).{sheet.hint(p.get('hint'))}"
    sheet.add(f"beat-{beat['id']}", "beat", beat["at_s"], title, watch, readings, pointer("flow", "beats", index),
              p["units"] if kind == "wave" else ())


def with_names(line: dict, name: Callable[[str], str]) -> str:
    """What to watch for in ``line``, with each unit's name before its id. A sheet from before ``units`` keeps its ids."""
    watch = line["watch"]
    if ids := line.get("units"):
        found = re.compile(rf"\b({'|'.join(map(re.escape, sorted(ids, key=len, reverse=True)))})\b")
        watch = found.sub(lambda m: m[0] if name(m[0]) == m[0] else f"{name(m[0])} ({m[0]})", watch)
    return watch


def sheet_markdown(sheet: dict, trial: dict, name: Callable[[str], str] = str) -> str:
    """The play sheet of ``trial`` as a page. ``name`` gives what the game calls a unit, by its id."""
    title, folder = sheet["title"], sheet["mod_folder"]
    unverified = "" if trial["verified"] else ", which the kit has not been verified on"
    out = [f"# {title}: play sheet, trial {trial['n']}", "",
           f"Built for game version {trial['game_build'] or 'unknown'}{unverified}. Mod folder `{folder}`. Times count "
           f"from {sheet['clock']}.", "",
           "## If it won't load", "",
           f"- It has failed if “{title}” is missing from the Operations menu, a “Fatal error” box appears (copy its "
           "text), or WARNO stops working (close the box without sending: WARNO leaves a crash folder, and Diagnose in "
           "the studio reads it, or `warno-launch-triage` from a terminal).",
           "- A “Relaunch Game” prompt means a Gameplay mod is still on. Don't accept it: switch every Gameplay mod off "
           "in the Mod Center and start again [[gameplay-mod-relaunch]].", "",
           "## Install", "",
           "1. Close WARNO, then press Install in the studio, or run the share installer of `python -m "
           "modkit.core.install` (`warno-probe-and-playtest`). It copies the mod and switches it on.",
           f"2. Start WARNO. In the Mod Center, `{folder}` is on and every Gameplay mod is off.",
           f"3. Open Operations and pick “{title}”.", "",
           f"To remove it: switch it off in the Mod Center, or delete `{folder}` from WARNO's `mod` folder with WARNO "
           "closed.", "", "## One run", ""]
    group = None
    for n, line in enumerate(sheet["lines"], 1):
        if line["group"] != group:
            group = line["group"]
            out += [f"**{GROUPS[group]}**", ""]
        at = f" ({clock(line['at_s'])})" if line["at_s"] is not None else ""
        out += [f"{n}. **{line['title']}{at}.** {with_names(line, name)}", *(f"   - {r}" for r in line["readings"]), ""]
    return "\n".join([*out, "## Report", "",
                      "For each line: seen, not seen, wrong, or didn't watch. An honest blank is fine.", ""])
