"""What an agent without the checkout can read of the toolkit: the skills of every installed component (the same
instructions Claude Code follows, step by step), the functions and classes of ``modkit.ops`` (and the few of
``modkit.core`` they take), the worked examples and the knowledge records.

Read-only, and nothing outside the shelves is reachable. All of it is the toolkit's own public text: no game data and
no file of the modder's. The components are found as installed (``modkit.core.components.installed_components``), so a
plain install from the plugins' folders has every shelf an editable one has. A shelf that should be there and is not
is listed as missing, with what to do, never left out.
"""
from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

import modkit.ops
from modkit.core import components
from modkit.core import gates as core_gates
from modkit.studio import workspace

PAGE = 36_000           # characters of one answer: an MCP host cuts off a much longer one
HITS_MAX = 60
CONSTANT_MAX = 400      # a longer constant is shown in an outline by its first line
REINSTALL = "install the toolkit's components from their plugin folders again (warno-setup, step 2)"

_OPS = Path(next(iter(modkit.ops.__path__)))
_CORE = Path(core_gates.__file__).parent

# The toolkit's modules: name -> (file, what it is). A name of a module ends in .py, and it reads as an outline.
MODULES: dict[str, tuple[Path, str]] = {
    "ops/operation/doc.py": (_OPS / "operation" / "doc.py",
                             "the operation document: the recipe, its beats and their parameters"),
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
}
TEXT = {".md", ".py", ".toml", ".json"}     # what of an example is read: its words and its code, not its pages


def _first_line(text: str) -> str:
    return next((ln.strip() for ln in text.strip().splitlines() if ln.strip()), "")


def _skill_about(path: Path) -> str:
    """A skill's description, from its front matter: when to follow it."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "a skill"
    found = re.search(r"^description:\s*(.+)$", text.split("\n---", 1)[0], re.M)
    return found.group(1).strip() if found else "a skill"


def _reference_about(path: Path, skill: str) -> str:
    try:
        heading = _first_line(path.read_text(encoding="utf-8")).lstrip("# ").strip()
    except OSError:
        heading = ""
    return f"{skill}'s reference" + (f": {heading}" if heading else "")


def _example_about(rel: Path, path: Path) -> str:
    if rel.name == "README.md" and len(rel.parts) == 1:
        return "what it does, and how it is built"
    if rel.name == "operation.json":
        return "its operation document"
    if path.suffix == ".py":
        try:
            doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8")))
        except (OSError, SyntaxError, ValueError):
            doc = None
        if doc:
            return _first_line(doc)
    return f"its {rel.stem.replace('-', ' ').replace('_', ' ')}"


def _example(folder: Path) -> dict[str, tuple[Path, str]]:
    """One worked example, wherever its files are: the README, docs/*.md, operation.json, the toml files, and the
    text files of every Python package in it (a folder with ``__init__.py``)."""
    files = [folder / "README.md", folder / "operation.json", *sorted((folder / "docs").glob("*.md"))]
    packages = [p.parent for p in folder.rglob("__init__.py") if "__pycache__" not in p.parts]
    files += [f for pkg in packages for f in sorted(pkg.iterdir()) if f.suffix in TEXT]
    files += sorted(f for f in folder.rglob("*.toml") if "__pycache__" not in f.parts)
    out: dict[str, tuple[Path, str]] = {}
    for f in files:
        rel = f.relative_to(folder)
        if f.is_file() and f.suffix in TEXT and not f.is_symlink():
            out.setdefault(f"example/{folder.name}/{rel.as_posix()}", (f, _example_about(rel, f)))
    return out


def _wanted_skills() -> list[str]:
    """The skills the Studio's steps name, which must be on the shelves."""
    from modkit.studio import workflow      # its document readers are not needed to start the MCP server
    return [s for names in (workflow.BEFORE, *workflow.SKILLS.values()) for s in names]


@functools.cache
def shelves() -> dict[str, tuple[Path | None, str]]:
    """name -> (file, what it is). The file is None for a shelf that is missing; its words say what to do."""
    out: dict[str, tuple[Path | None, str]] = {}
    found = components.installed_components()
    for name in sorted(found):
        for skill in sorted((found[name] / "skills").glob("*/SKILL.md")):
            out[f"skill/{skill.parent.name}/SKILL.md"] = (skill, _skill_about(skill))
            for ref in sorted((skill.parent / "references").glob("*")):
                if ref.is_file() and ref.suffix == ".md":
                    out[f"skill/{skill.parent.name}/references/{ref.name}"] = (ref, _reference_about(ref, skill.parent.name))
    for skill in _wanted_skills():
        out.setdefault(f"skill/{skill}/SKILL.md", (None, f"missing: no installed component has this skill; {REINSTALL}"))
    for name, (path, about) in MODULES.items():
        out[name] = (path, about) if path.is_file() else (None, f"missing: {about}; {REINSTALL}")
    for name in sorted(found):
        for folder in sorted(p for p in (found[name] / "examples").glob("*") if p.is_dir()):
            out |= _example(folder)
    if not any(n.startswith("example/") for n in out):
        out["example/"] = (None, f"missing: the worked examples, which come with warno-ops; {REINSTALL}")
    return out


class LibraryError(ValueError):
    """No such text, or no such name in it."""


def listing() -> list[dict]:
    """Every shelf, with what it is; one that is missing says so (``missing``) and what to do."""
    return [{"file": name, "about": about} | ({} if path else {"missing": True})
            for name, (path, about) in shelves().items()]


def _named(node: ast.stmt) -> list[str]:
    if isinstance(node, ast.FunctionDef | ast.ClassDef):
        return [node.name]
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    return [t.id for t in targets if isinstance(t, ast.Name)]


@functools.cache
def _text(name: str) -> str:
    """The file's text."""
    path, about = shelves().get(name, (None, ""))
    if path is None or not path.is_file():
        raise LibraryError(f"{name} is {about}" if about.startswith("missing") else
                           f"there is no {name!r} in the library; list_library gives its files")
    return path.read_text(encoding="utf-8")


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
        text = outline(name) if name in MODULES else _text(name)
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
        if row.get("missing"):
            continue
        name = row["file"]
        spans = [(n.lineno, n.end_lineno, _named(n)[0]) for n in _statements(name) if _named(n)] \
            if name.endswith(".py") else []
        for i, line in enumerate(_text(name).splitlines(), 1):
            if q in line.lower():
                out.append({"file": name, "in": next((n for a, b, n in spans if a <= i <= b), None),
                            "text": line.strip()[:220]})
    # The definition itself first, then the rest as listed: the skills, the toolkit, the examples.
    out.sort(key=lambda h: not re.match(rf"(def |class )?{re.escape(q)}\b", h["text"].lower()))
    return out[:HITS_MAX]


def record(record_id: str) -> dict:
    """A knowledge record, whole: ``{id, kind, text}``."""
    corpus = workspace.corpus()   # the kit's records and the modder's own
    wanted = record_id.strip().strip("[]")
    for store in (corpus.mechanisms, corpus.lessons, corpus.trials):
        if wanted in store:
            found = store[wanted]
            status = getattr(found, "status", "") or getattr(found, "outcome", "")
            return {"id": wanted, "kind": found.record_kind, "status": status,
                    "title": getattr(found, "title", "") or getattr(found, "result", ""), "text": found.body.strip()}
    raise LibraryError(f"there is no record {wanted!r}; search_knowledge finds them")
