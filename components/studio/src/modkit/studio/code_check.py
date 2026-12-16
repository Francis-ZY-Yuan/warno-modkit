"""What can be found wrong in an Operation's code without running it: names that do not exist.

Only the modder's Build runs the code, and it stops at the first failure, so an agent that writes the code would need a
build per misspelt name. These checks read the code as text. The toolkit's own modules (``modkit.*``) are imported to be
compared with; the Operation's are only parsed.
"""
from __future__ import annotations

import ast
import builtins
import importlib
import importlib.util
import inspect
import types
from collections.abc import Iterator, Mapping
from typing import Any

PROBLEMS_MAX = 40
MODULE_NAMES = {"__file__", "__name__", "__doc__", "__package__", "__path__", "__spec__", "__annotations__"}


def _module(name: str) -> Any:
    """The toolkit's module ``name``, or None when there is none."""
    try:
        return importlib.import_module(name) if importlib.util.find_spec(name) else None
    except (ImportError, ValueError):
        return None


def _top(tree: ast.Module) -> set[str] | None:
    """The names a module of the Operation has once imported; None when it imports ``*``, so that they are unknown."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.ClassDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            if any(a.name == "*" for a in node.names):
                return None
            names |= {a.asname or a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return names


def _globals_read(code: types.CodeType) -> Iterator[tuple[str, int]]:
    import dis
    line = code.co_firstlineno
    for step in dis.get_instructions(code):
        line = step.positions.lineno if step.positions and step.positions.lineno else line
        if step.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
            yield step.argval, line
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            yield from _globals_read(const)


def _fits(target: Any, call: ast.Call) -> str | None:
    """Why ``call`` does not fit the toolkit's ``target``, or None."""
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return None
    try:
        signature.bind(*call.args, **{k.arg: k.value for k in call.keywords})
    except TypeError as exc:
        return f"{exc}; it is {target.__name__}{signature}"
    return None


def problems(files: Mapping[str, str], only: set[str] | None = None) -> list[str]:
    """``<file>:<line>: <what>`` for each name in the Python ``files`` (path from the Operation's folder: text) that does
    not exist, and each call that a toolkit function does not take. ``only``: the files to report on. A file that does
    not parse is left to the syntax check."""
    trees: dict[str, ast.Module] = {}
    for path, text in files.items():
        if path.endswith(".py"):
            try:
                trees[path] = ast.parse(text)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                pass
    modules = {p.removeprefix("code/").removesuffix(".py").removesuffix("/__init__").replace("/", "."): p
               for p in files if p.endswith(".py")}
    out: list[str] = []
    for path, tree in trees.items():
        if only is not None and path not in only:
            continue
        dotted = path.removeprefix("code/").removesuffix(".py").split("/")[:-1]     # the package the file is in
        known: dict[str, Any] = {}      # a name here -> the toolkit's module or object it stands for

        def tell(node: ast.AST, what: str, at: str = path) -> None:
            out.append(f"{at}:{getattr(node, 'lineno', 1)}: {what}")

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] == "modkit":
                        if (found := _module(a.name)) is None:
                            tell(node, f"there is no module {a.name}")
                        elif a.asname:
                            known[a.asname] = found
            elif isinstance(node, ast.ImportFrom):
                base = dotted[:len(dotted) - node.level + 1] if node.level else []
                source = ".".join([*base, *([node.module] if node.module else [])])
                if source.split(".")[0] == "modkit":
                    found = _module(source)
                    if found is None:
                        tell(node, f"there is no module {source}")
                        continue
                    for a in node.names:
                        if a.name == "*":
                            continue
                        thing = getattr(found, a.name, None) if hasattr(found, a.name) else _module(f"{source}.{a.name}")
                        if thing is None and not hasattr(found, a.name):
                            tell(node, f"{source} has no {a.name}")
                        else:
                            known[a.asname or a.name] = thing
                elif source in modules and modules[source] in trees:
                    names = _top(trees[modules[source]])
                    for a in node.names:
                        if names is not None and a.name != "*" and a.name not in names \
                                and f"{source}.{a.name}" not in modules:
                            tell(node, f"{modules[source]} has no {a.name}")
                elif source.split(".")[0] in {m.split(".")[0] for m in modules} and source not in modules:
                    tell(node, f"there is no module {source} in the Operation's code")
        # A name the file also gives another meaning somewhere is not judged.
        stored = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} \
            | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
        known = {name: thing for name, thing in known.items() if name not in stored}

        def meant(node: ast.expr, known: dict[str, Any] = known) -> Any:
            if isinstance(node, ast.Name):
                return known.get(node.id)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                    and isinstance(owner := known.get(node.value.id), types.ModuleType):
                return getattr(owner, node.attr, None)
            return None

        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                    and isinstance(owner := known.get(node.value.id), types.ModuleType) and not hasattr(owner, node.attr):
                tell(node, f"{owner.__name__} has no {node.attr}")
            elif isinstance(node, ast.Call) and callable(target := meant(node.func)) and (why := _fits(target, node)):
                tell(node, why)
        top = _top(tree)
        if top is not None:
            have = top | set(dir(builtins)) | MODULE_NAMES
            for name, line in dict.fromkeys(_globals_read(compile(tree, path, "exec"))):
                if name not in have and not name.startswith("__"):
                    out.append(f"{path}:{line}: {name} is not defined")
    return out[:PROBLEMS_MAX]
