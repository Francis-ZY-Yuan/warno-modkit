"""Where an Operation stands on the way from an idea to a shared mod, as data for the page's navigation and for an agent.

The steps are the route Operation Twin Strike was made by (Contract 5 of the studio's design): brief, map and zones,
phases and objectives, forces and deck, presentation, implementation, build and trial, ship. Each has a state, ``empty``,
``started``, ``ready`` or ``problems``, with the reason in a line, and the skills that say how it is done (``SKILLS``:
the same ones Claude Code follows, which the MCP library serves). Nothing here runs a gate, reads the game or uploads.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from modkit.core import workshop
from modkit.ops.operation import doc as opdoc
from modkit.ops.operation import trials
from modkit.ops.operation.built import in_a_line
from modkit.studio import code_package, places

ITEM = "workshop/item.toml"       # in the Operation's folder, as warno-ship keeps it
_OUTCOMES = {"menu": "the game did not reach its menu", "load": "it did not load", "stopped": "it stopped before its end",
             "trouble": "something was missing or wrong", "unclear": "the report does not say whether it was played out"}

State = tuple[str, str]

# The skills of each step, as the warno-studio skill's table gives them; BEFORE comes before the first step.
BEFORE = ("warno-setup",)
SKILLS: dict[str, tuple[str, ...]] = {
    "brief": ("warno-new-operation", "warno-stock-precedent"),
    "map": ("warno-new-operation", "warno-stock-precedent"),
    "phases": ("warno-op-storyboard",),
    "forces": ("warno-new-operation",),
    "presentation": ("warno-localization",),
    "implementation": ("warno-new-operation", "warno-stock-precedent"),
    "build": ("warno-gates", "warno-probe-and-playtest", "warno-launch-triage", "warno-record-finding"),
    "ship": ("warno-ship",),
}


def _count(n: int, what: str) -> str:
    return f"{n} {what}" if n == 1 else f"{n} {what[:-1]}ies" if what.endswith("y") else f"{n} {what}s"


def _brief(doc: Any) -> State:
    b = doc.brief
    if not any(b.model_dump().values()):
        return "empty", "Write down what the Operation is for"
    missing = [what for what, given in (("the intent", b.intent.strip()), ("a goal", b.goals)) if not given]
    return ("started", f"Still to write: {' and '.join(missing)}") if missing else \
        ("ready", f"The intent and {_count(len(b.goals), 'goal')}")


def _map(doc: Any) -> State:
    drawn = f"{_count(len(doc.zones), 'zone')}, {_count(len(doc.points), 'point')}" + (", cut" if doc.map.cut else "")
    if doc.zones or doc.map.cut:
        return "ready", f"{doc.map.stock}: {drawn}"
    return ("started", f"{doc.map.stock}: {drawn}; draw the zones, or cut the map") if doc.points else \
        ("empty", f"{doc.map.stock}, with nothing drawn on it")


def _phases(doc: Any) -> State:
    given = {"phase": doc.phases, "objective": doc.objectives, "ending": doc.endings}
    if not any(given.values()):
        return "empty", "Write down the phases, each with what ends it"
    missing = [f"{what}s" for what, rows in given.items() if not rows]
    return ("started", f"No {' and no '.join(missing)} yet") if missing else \
        ("ready", ", ".join(_count(len(rows), what) for what, rows in given.items()))


def _forces(doc: Any) -> State:
    rows = [*doc.forces.player, *doc.forces.enemy]
    marks = [m for m in doc.marks if m.unit]
    found = [_count(len(r), what) for r, what in ((doc.deck, "deck card"), (rows, "starting unit row"),
                                                  (marks, "unit placed in the plan")) if r]
    if marks:
        found[-1] = f"{len(marks)} placed in the plan"
    if any(s.get("oob") for s in doc.page.sections):
        found.append("an order of battle on the authoring page")
    return ("ready", ", ".join(found)) if found else ("empty", "No unit is named yet")


def _presentation(doc: Any, in_code: dict | None = None) -> State:
    tokens = [texts for rows in (in_code or doc.texts).values() for texts in rows.values()]
    if not tokens:
        return "empty", "No text is written yet"
    languages = sorted({lang for texts in tokens for lang in texts}, key=lambda lang: (lang != "US", lang))
    short = {lang: n for lang in languages if (n := sum(not texts.get(lang, "").strip() for texts in tokens))}
    if doc.implementation.kind == "code" and not in_code and doc.map.stock in opdoc.stock_maps() \
            and doc.texts == opdoc.new(doc.identity.name, doc.map.stock).texts:
        return "started", "Still the texts of a new Operation; the mod has its package's own"
    if short:
        return "started", "Texts missing: " + ", ".join(f"{n} in {lang}" for lang, n in short.items())
    if in_code:
        return "ready", f"{_count(len(tokens), 'text')} from the mod's code in {', '.join(languages)}"
    return "ready", f"{_count(len(tokens), 'text')} in {', '.join(languages)}"


def _implementation(doc: Any) -> State:
    if doc.implementation.kind == "recipe":
        return "ready", f"The {doc.flow.recipe} recipe with {_count(len(doc.flow.beats), 'beat')}"
    if not doc.implementation.package:
        return "empty", "Written as code, with no package named yet"
    return "ready", f"The package {doc.implementation.package}, which a build runs"


def _build(loop: dict) -> State:
    trial = loop["trial"]
    if loop["running"]:
        return "started", f"The {loop['running']['step']} step is running"
    if trial is None:
        return "empty", "Not built yet"
    steps, name = trial["steps"], f"Trial {trial['n']}"
    if loop["changed"]:
        return "started", f"Changed since trial {trial['n']}: build again"
    if steps["build"]["status"] != "ok":
        return "problems", f"{name}: the build failed"
    if steps["debrief"]:
        outcome = steps["debrief"]["outcome"]
        if outcome == "clean":
            return "ready", f"{name} was played to its end"
        return "started" if outcome == "unclear" else "problems", f"{name}: {_OUTCOMES.get(outcome, outcome)}"
    if not steps["install"]:
        return "started", f"{name} is built: install it"
    if steps["install"]["status"] != "ok":
        return "problems", f"{name}: the install failed"
    return "started", f"{name} is installed: play it and report"


# The row of ``ship_needs`` each field of ``workshop.problems`` is about; any other is the page's.
_SHIP_ROWS = {"id": "item", "title": "item", "preview": "preview", "changes": "note"}


def ship_needs(doc: Any, folder: Path, played: State) -> list[dict]:
    """What ``warno-ship`` asks for before an upload, read from ``workshop/item.toml`` in the Operation's ``folder``
    and checked as ``modkit.core.workshop.validate`` checks it. A row whose detail is those checks' lines also has them
    as ``problems``, each ``{id, values}`` (``workshop.PROBLEMS``), which the page translates."""
    out: list[dict] = []

    def add(id_: str, label: str, present: object, detail: str, found: list | None = None) -> None:
        out.append({"id": id_, "label": label, "present": bool(present), "detail": detail})
        if found:
            out[-1]["problems"] = [{"id": p.id, "values": p.values} for p in found]
    add("played", "A build played to its end", played[0] == "ready", played[1])
    item, why = None, ""
    try:
        item = workshop.load_item(folder / ITEM)
    except FileNotFoundError:
        why = f"There is no {ITEM} in the Operation's folder"
    except (OSError, ValueError) as exc:     # its ValueErrors name the file and the field; an OSError has a local path
        why = str(exc) if isinstance(exc, ValueError) else f"{ITEM} does not read"
    if item is None:
        add("item", "The Workshop item", False, why)
        for id_, label in (("page", "The item's page"), ("preview", "The main image"), ("note", "The change note")):
            add(id_, label, False, f"Needs {ITEM} first")
        return out
    # The kit's own checks of the item (title length, description size, preview, placeholders, gallery), each on the
    # row of what it is about. An ID of 0 is no problem before the first upload: that upload gives it one.
    problems: dict[str, list[workshop.Problem]] = {}
    for found in workshop.problems(item):
        if found.id == "id-not-workshop" and item.id == 0:
            continue
        problems.setdefault(_SHIP_ROWS.get(found.field, "page"), []).append(
            workshop.Problem(found.id, trials.plain(found.values)))

    def told(id_: str, said: str) -> str:
        return "; ".join(p.message for p in problems[id_]) if id_ in problems else said
    found = None
    if item.mod_name != doc.identity.mod_folder:
        why = f"mod_name is {item.mod_name}; the mod's folder is {doc.identity.mod_folder}"
    elif not item.title.strip():
        why = "It has no title"
    else:
        why, found = told("item", ""), problems.get("item")
    add("item", "The Workshop item", not why, why or (
        f"Item {item.id}" if item.id > 0 else "No ID yet: the first upload gives it one"), found)
    add("page", "The item's page", item.template.strip() and "page" not in problems, told("page", (
        "The description is written" if item.template.strip() else "The description file is missing or empty")),
        problems.get("page"))
    add("preview", "The main image", item.preview.is_file() and "preview" not in problems,
        told("preview", "There" if item.preview.is_file() else "The file is missing"), problems.get("preview"))
    coming = any(r.update is None for r in item.releases)
    add("note", "The change note", coming and "note" not in problems, told("note", "Written for the next upload" if coming
        else "Write the next upload's note as [next] in the changes file"), problems.get("note"))
    return out


# id, title, the document's fields, the checks that speak of it, and what says how far it is
_STEPS: list[tuple[str, str, tuple[str, ...], tuple[str, ...], Callable[[Any], State]]] = [
    ("brief", "Brief", ("/brief",), (), _brief),
    ("map", "Map and zones", ("/map", "/points", "/zones", "/arrivals"), ("map", "points", "zones", "arrivals"), _map),
    ("phases", "Phases and objectives", ("/phases", "/objectives", "/endings", "/marks", "/difficulty", "/economy"),
     ("design-phases", "design-objectives", "design-endings", "design-marks", "design-page"), _phases),
    ("forces", "Forces and deck", ("/forces", "/deck"), ("forces", "items", "deck"), _forces),
    ("presentation", "Presentation", ("/texts", "/page"), ("texts", "design-texts"), _presentation),
    ("implementation", "Implementation", ("/implementation", "/identity", "/flow"), ("identity", "flow", "implementation"),
     _implementation),
]


def _code_texts(folder: Path) -> dict:
    try:
        return code_package.texts(folder)
    except code_package.CodeError:
        return {}


def steps(doc: Any, checks: list[dict], loop: dict, folder: Path) -> list[dict]:
    """The eight steps in order, each with its ``skills``. ``checks`` are the document's own and the design's, as the
    API gives them, ``loop`` the state of the trials (``pipeline``), ``folder`` the Operation's."""
    out = []
    for id_, title, pointers, ids, look in _STEPS:
        problems = [{k: c[k] for k in ("id", "message", "where")} for c in checks if not c["ok"] and c["id"] in ids]
        state, reason = look(doc)
        if id_ == "presentation" and doc.implementation.kind == "code" and (said := _code_texts(folder)):
            state, reason = _presentation(doc, said)
        if id_ == "forces" and doc.implementation.kind == "code" and not loop["forces"] \
                and not any(s.get("oob") for s in doc.page.sections):
            state, reason = "started", "The units are in the mod's code: a build shows them here"
        if id_ == "map" and (names := places.unplaced(folder.name, doc)):
            state = "started" if state == "ready" else state
            reason = f"Named in the design, with no place on the map: {', '.join(names)}"
        if id_ == "forces" and (mod := loop["forces"]):
            state = "ready"
            reason = f"In build {mod['n']}: {in_a_line(mod)}" + ("" if mod["current"] else ". Changed since")
        # What is not written yet is said as that, not as a fault.
        if problems and state == "ready":
            more = len(problems) - 1
            state, reason = "problems", problems[0]["message"] + (f" (and {more} more)" if more else "")
        out.append({"id": id_, "title": title, "state": state, "reason": reason, "pointers": list(pointers),
                    "problems": problems, "skills": list(SKILLS[id_])})
    built = _build(loop)
    out.append({"id": "build", "title": "Build and trial", "state": built[0], "reason": built[1], "pointers": [],
                "problems": [], "skills": list(SKILLS["build"])})
    needs = ship_needs(doc, folder, built)
    missing = [n["label"] for n in needs if not n["present"]]
    out.append({"id": "ship", "title": "Ship", "pointers": [], "problems": [], "needs": needs,
                "skills": list(SKILLS["ship"]),
                "state": "ready" if not missing else "empty" if len(missing) == len(needs) else "started",
                "reason": f"Missing: {', '.join(m[0].lower() + m[1:] for m in missing)}" if missing
                else "Everything is there: the modder uploads it with the game's own tool"})
    return out
