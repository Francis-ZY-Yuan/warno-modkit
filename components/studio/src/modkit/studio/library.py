"""What an agent without the checkout can read of the toolkit, to write an Operation as code: the guides, the functions
and classes of ``modkit.ops`` (and the few of ``modkit.core`` they take), worked examples and the knowledge records.

Read-only, and nothing outside ``SHELVES`` is reachable. All of it is the toolkit's own public text: no game data and
no file of the modder's. Open Door and the probes built for it are not among the examples, and the tables of Geisa that
only they use (``HIDDEN``) are left out of the modules' text: they are one Operation's design, not the toolkit's.
"""
from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

import modkit.ops
from modkit.core import gates as core_gates
from modkit.core import knowledge

PAGE = 36_000           # characters of one answer: an MCP host cuts off a much longer one
HITS_MAX = 60
CONSTANT_MAX = 400      # a longer constant is shown in an outline by its first line
HIDDEN = {"_POINTS", "GEISA_POINTS", "GEISA_BOXES", "GEISA_SOVIET_ROWS"}

_OPS = Path(next(iter(modkit.ops.__path__)))
_CORE = Path(core_gates.__file__).parent
_COMPONENT = _OPS.parents[2]        # components/ops
_STUDIO = Path(__file__).parent
_SKILL = _COMPONENT / "skills" / "warno-new-operation"
_TWIN, _SMALL = _COMPONENT / "examples" / "twin-strike", _COMPONENT / "examples" / "probes" / "probes"

# name -> (file, what it is). A name of a module ends in .py.
SHELVES: dict[str, tuple[Path, str]] = {
    "guide/new-operation.md": (_SKILL / "SKILL.md", "how an Operation is built as code, step by step, and the common "
                               "mistakes (its commands are for a checkout: here the modder builds on the page)"),
    "guide/op-anatomy.md": (_SKILL / "references" / "op-anatomy.md", "what a build takes in, writes and checks"),
    "guide/script-recipes.md": (_SKILL / "references" / "script-recipes.md",
                                "each thing a mission does, the block that builds it and the record that proves it"),
    "guide/document.md": (_STUDIO / "opdoc.py", "the operation document: the recipe, its beats and their parameters"),
    **{f"ops/{n}.py": (_OPS / f"{n}.py", what) for n, what in (
        ("mission", "composed pieces: the script frame, waves, lanes, dialogs asked again, zone races, endings"),
        ("shapes", "beats, conditions, orders, hints, objectives, cards, zones, and Minimap, which places items"),
        ("bricks", "the single script nodes the rest is made of"),
        ("script", "the script's root, the deployment phase, the HUD"),
        ("profile", "OpProfile and Content: what an Operation's package gives the build"),
        ("maps", "the stock maps and a cut of one"), ("forces", "formations, shares and the Operation's own deck"),
        ("models", "the plain types: ForceRow, Knobs, Ending, ..."), ("strings", "the string table"),
        ("leveldesign", "the map items and their GUIDs"), ("zones", "the zone files"), ("graph", "nodes"),
        ("items", "the Assets pack's rules"), ("gates", "every rule a build is held to"),
        ("menuart", "the menu's map card"), ("build", "the build driver"))},
    "core/models.py": (_CORE / "models.py", "Point and Box"),
    "example/small/__init__.py": (_SMALL / "__init__.py", "the probes' CONTENTS (only empty.py of them is here)"),
    "example/small/empty.py": (_SMALL / "empty.py", "the smallest Operation: one tank holds a point. Start here"),
    "example/small/empty.strings.toml": (_SMALL / "empty.strings.toml", "its texts"),
    "example/small/profile.py": (_SMALL / "profile.py", "its profile, on Geisa"),
    "example/small/geisa.py": (_SMALL / "geisa.py", "its Minimap"),
    "example/twin-strike/README.md": (_TWIN / "README.md", "a full mission on a cut of Twin Cities: what it does"),
    "example/twin-strike/design.md": (_TWIN / "docs" / "design.md", "its design"),
    **{f"example/twin-strike/{n}": (_TWIN / "twinstrike" / n, what) for n, what in (
        ("__init__.py", "its CONTENTS"), ("profile.py", "its profile"), ("map.py", "its places and zones"),
        ("forces.py", "its forces and deck"), ("op.py", "its mission"), ("strings.py", "its string table's loader"),
        ("strings.toml", "its texts, English and Chinese"))},
}


class LibraryError(ValueError):
    """No such text, or no such name in it."""


def listing() -> list[dict]:
    return [{"file": name, "about": about} for name, (path, about) in SHELVES.items() if path.is_file()]


def _named(node: ast.stmt) -> list[str]:
    if isinstance(node, ast.FunctionDef | ast.ClassDef):
        return [node.name]
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    return [t.id for t in targets if isinstance(t, ast.Name)]


@functools.cache
def _text(name: str) -> str:
    """The file's text. In a module of ``modkit.ops``, without ``HIDDEN``'s assignments."""
    if name not in SHELVES or not SHELVES[name][0].is_file():
        raise LibraryError(f"there is no {name!r} in the library; list_library gives its files")
    text = SHELVES[name][0].read_text(encoding="utf-8")
    if name.startswith("ops/"):
        lines = text.splitlines()
        for node in ast.parse(text).body:
            at_hidden = isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id in HIDDEN
                for t in node.targets)
            if at_hidden or HIDDEN & set(_named(node)):
                for i in range(node.lineno - 1, node.end_lineno):
                    lines[i] = ""
        text = "\n".join(lines) + "\n"
    return text


def _statements(name: str) -> list[ast.stmt]:
    return [n for n in ast.parse(_text(name)).body if not isinstance(n, ast.Import | ast.ImportFrom)]


def _source(name: str, node: ast.stmt) -> str:
    """The statement's text, with its decorators and the comment lines right above it."""
    lines = _text(name).splitlines()
    first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))]) - 1
    while first and lines[first - 1].startswith("#"):
        first -= 1
    return "\n".join(lines[first:node.end_lineno])


def _signature(name: str, node: ast.FunctionDef, pad: str = "") -> str:
    head = " ".join(ln.strip() for ln in _text(name).splitlines()[node.lineno - 1:node.body[0].lineno - 1]) \
        if node.body[0].lineno > node.lineno else ""
    doc = " ".join((ast.get_docstring(node) or "").split())
    return f"{pad}{head or f'def {node.name}(...):'}" + (f"\n{pad}    # {doc}" if doc else "")


def outline(name: str) -> str:
    """A module in short: its docstring, and each public constant, class and function with its signature and words."""
    out = [ast.get_docstring(ast.parse(_text(name))) or ""]
    for node in _statements(name):
        names = _named(node)
        if not names or names[0].startswith("_"):
            continue
        if isinstance(node, ast.FunctionDef):
            out.append(_signature(name, node))
        elif isinstance(node, ast.ClassDef):
            fields = [_source(name, n) if isinstance(n, ast.AnnAssign) else _signature(name, n, "    ")
                      for n in node.body if isinstance(n, ast.AnnAssign)
                      or isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
            doc = " ".join((ast.get_docstring(node) or "").split())
            out.append("\n".join([f"class {node.name}({', '.join(ast.unparse(b) for b in node.bases)}):  # {doc}",
                                  *fields]))
        else:
            source = _source(name, node)
            out.append(source if len(source) <= CONSTANT_MAX else
                       f"{ast.unparse(node)[:100]} ...  # {len(source)} characters: read it by its name")
    return "\n\n".join(out)


def read(name: str, define: str | None = None, from_line: int = 1) -> dict:
    """``{file, lines, text, next_line}``: one definition of a module (``define``), the outline of a toolkit module, or
    the text of any other file. ``next_line`` is where the next part starts, null at the end."""
    if define is not None:
        if not name.endswith(".py"):
            raise LibraryError(f"{name} is not Python: leave define out")
        found = [n for n in _statements(name) if define in _named(n)]
        if not found:
            raise LibraryError(f"{name} defines no {define!r}; search_library finds where a name is")
        text = _source(name, found[0])
    else:
        text = outline(name) if name.startswith(("ops/", "core/")) else _text(name)
    lines = text.splitlines()
    if not 1 <= from_line <= max(len(lines), 1):
        raise LibraryError(f"it has {len(lines)} lines")
    size, end = 0, from_line - 1
    while end < len(lines) and (size := size + len(lines[end]) + 1) <= PAGE:
        end += 1
    end = max(end, from_line)       # a line longer than a page still goes out
    return {"file": name, "lines": len(lines), "text": "\n".join(lines[from_line - 1:end]),
            "next_line": end + 1 if end < len(lines) else None}


def search(q: str) -> list[dict]:
    """The lines holding ``q``, whatever the case, each with the definition it is in."""
    q = q.strip().lower()
    if not q:
        raise LibraryError("search for a word or a name")
    out = []
    for row in listing():
        name = row["file"]
        spans = [(n.lineno, n.end_lineno, _named(n)[0]) for n in _statements(name) if _named(n)] \
            if name.endswith(".py") else []
        for i, line in enumerate(_text(name).splitlines(), 1):
            if q in line.lower():
                out.append({"file": name, "in": next((n for a, b, n in spans if a <= i <= b), None),
                            "text": line.strip()[:220]})
    # The definition itself first, then the toolkit, the guides and the examples as listed.
    out.sort(key=lambda h: not re.match(rf"(def |class )?{re.escape(q)}\b", h["text"].lower()))
    return out[:HITS_MAX]


def record(record_id: str) -> dict:
    """A knowledge record, whole: ``{id, kind, text}``."""
    corpus = knowledge.installed_corpus()
    wanted = record_id.strip().strip("[]")
    for store in (corpus.mechanisms, corpus.lessons, corpus.trials):
        if wanted in store:
            found = store[wanted]
            status = getattr(found, "status", "") or getattr(found, "outcome", "")
            return {"id": wanted, "kind": found.record_kind, "status": status,
                    "title": getattr(found, "title", "") or getattr(found, "result", ""), "text": found.body.strip()}
    raise LibraryError(f"there is no record {wanted!r}; search_knowledge finds them")
