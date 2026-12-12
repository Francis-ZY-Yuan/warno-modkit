"""The tools the model gets, defined once as JSON Schema (``providers`` maps them to each kind), and what runs them.

``get_operation`` is answered from the document the chat was given and ``propose_change`` ends the turn; the rest is a
``Toolbox``, which the server supplies. No tool writes the document.
"""
from __future__ import annotations

import functools
import json
import re
from typing import Any, Protocol

from modkit.core.knowledge import corpus as knowledge_corpus

PROPOSE = "propose_change"

PATCH_SCHEMA = {
    "type": "array",
    "description": "RFC 6902 JSON Patch against the operation document, operations in order.",
    "items": {
        "type": "object",
        "properties": {
            "op": {"type": "string", "enum": ["add", "remove", "replace"]},
            "path": {"type": "string", "description": "JSON pointer, such as /zones/0/ring or /flow/beats/-"},
            "value": {"description": "The new value, of the field's own type; left out for remove."},
        },
        "required": ["op", "path"],
    },
}


def _tool(name: str, description: str, **properties: dict) -> dict:
    return {"name": name, "description": description,
            "schema": {"type": "object", "properties": properties, "required": list(properties)}}


TOOLS: list[dict] = [
    _tool("get_operation", "The current operation document, in full."),
    _tool("list_maps", "The stock maps an Operation can use, with their size and playable area in minimap pixels."),
    _tool("search_units", "Find the units of the game whose name contains the text. Use the ids it returns.",
          q={"type": "string", "description": "Part of a unit's name, such as Abrams."}),
    _tool("search_knowledge", "Search the kit's records of what is proven, failed or untested in the game. Returns "
          "each record's id, status and summary; cite a record as [[id]].",
          q={"type": "string", "description": "Key words, such as reinforcement spawn."}),
    _tool("run_checks", "The checks the document would have with this patch applied. Changes nothing.",
          patch=PATCH_SCHEMA),
    _tool(PROPOSE, "Offer a change to the modder, who applies or discards it. Ends your turn. Run run_checks on the "
          "same patch first.", patch=PATCH_SCHEMA,
          summary={"type": "string", "description": "One or two sentences for the modder: what changes and why."}),
]
_SCHEMAS = {t["name"]: t["schema"] for t in TOOLS}


class Toolbox(Protocol):
    """What the server supplies. Results are JSON data; a raised exception is shown to the model as the tool's error."""

    def list_maps(self) -> list[dict]: ...

    def search_units(self, q: str) -> list[dict]: ...

    def search_knowledge(self, q: str) -> list[dict]: ...

    def run_checks(self, patch: list[dict]) -> list:
        """Every check (``id``, ``ok``, ``message``, ``where``; objects or dicts) of the document with ``patch``
        applied; an empty patch checks the document as it is. Raises when the patch does not apply."""


def read_arguments(name: str, arguments: dict) -> dict:
    """The arguments ``name`` takes, or ``ValueError`` in words the model can act on."""
    if name not in _SCHEMAS:
        raise ValueError(f"there is no tool {name!r}; the tools are {', '.join(_SCHEMAS)}")
    out = {}
    for key in _SCHEMAS[name]["required"]:
        if key not in arguments:
            raise ValueError(f"missing argument {key!r}")
        value = arguments[key]
        if key == "patch":
            value = _read_patch(value)
        elif not isinstance(value, str):
            raise ValueError(f"{key!r} must be a string")
        out[key] = value
    return out


def _read_patch(value: Any) -> list[dict]:
    if isinstance(value, str):  # weaker models send the list as JSON text
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError("'patch' must be a list of operations") from None
    if not isinstance(value, list):
        raise ValueError("'patch' must be a list of operations")
    for i, op in enumerate(value):
        if not isinstance(op, dict) or op.get("op") not in ("add", "remove", "replace") \
                or not isinstance(op.get("path"), str):
            raise ValueError(f"patch operation {i} needs an op (add, remove or replace) and a path")
        if op["op"] != "remove" and "value" not in op:
            raise ValueError(f"patch operation {i} ({op['op']}) needs a value")
    return value


def as_check(check: Any) -> dict:
    """A check as data, whether the toolbox gave an object or a dict."""
    get = check.get if isinstance(check, dict) else lambda k: getattr(check, k, None)
    return {"id": get("id"), "ok": bool(get("ok")), "message": get("message"), "where": get("where")}


# ---- the knowledge records ----

@functools.cache
def _installed_corpus() -> knowledge_corpus.Corpus:
    # Public records only: what is found here is sent to the provider.
    return knowledge_corpus.load(knowledge_corpus.discover()).restricted("public")


def search_knowledge(q: str, limit: int = 8, corpus: knowledge_corpus.Corpus | None = None) -> list[dict]:
    """The kit's records that match ``q``, best first, as ``{id, kind, status, summary}``: a ready implementation for
    a ``Toolbox``. A word in the ID or summary counts more than one in the body."""
    corpus = corpus or _installed_corpus()
    words = set(re.findall(r"[a-z0-9]+", q.lower()))
    found = []
    for r in [*corpus.mechanisms.values(), *corpus.lessons.values(), *corpus.trials.values()]:
        if r.record_kind == "trial":
            status, summary = r.outcome, r.result or r.symptom or r.cause
        else:
            status, summary = getattr(r, "status", ""), r.title
        head, body = f"{r.id} {summary}".lower(), r.body.lower()
        hits = [5 if w in head else 1 if w in body else 0 for w in words]
        if any(hits):
            rank = sum(h > 0 for h in hits), sum(hits)
            found.append((rank, {"id": r.id, "kind": r.record_kind, "status": status, "summary": summary}))
    found.sort(key=lambda x: x[0], reverse=True)  # stable: mechanisms before lessons before trials
    return [record for _, record in found[:limit]]
