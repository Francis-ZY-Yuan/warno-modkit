"""A Steam Workshop item's page, kept in a repository and checked against the live page.

An ``item.toml`` names the item and the files its page shows: ``id``, ``mod_name`` (``Config.ini``'s ``Name``, the
title every upload resets to), ``title``, ``description`` (a BBCode template), ``preview`` (the main image), ``gallery``
(the extra images, in order) and ``vars``, the ``{{name}}`` placeholders of the template; optionally ``changes``, the
item's change notes, and ``changes_shown``, how many releases the description's changelog shows (both below). A path
is relative to the toml's folder, or, when it starts with ``/``, to the repository root: the nearest folder above the
toml that holds ``.git`` (a folder, or a file in a worktree) or ``modkit.repo.toml``. A placeholder's value is
personal (such as the GitHub owner), so it is never in the tracked files: it comes from the git-ignored
``modkit.local.toml``, table ``[workshop.vars]``.

The live page is read from Steam's public ``GetPublishedFileDetails``, which needs no key: the title, description,
main image, visibility and counts, not the gallery. What sets each part of the page: [[workshop-item-page]].

An upload adds a change note (not every one: [[workshop-item-page]]), and WARNO's upload writes the same one,
``Game Version = <build>`` and ``Mod Version = <Config.ini's Version>`` (``DEFAULT_NOTE``); the item's owner replaces
it on the item's Change Notes page. The ``changes`` file (TOML) keeps the real notes, one table per upload, newest
first, each holding ``note`` (the text for the Change Notes page, Steam BBCode allowed) and optionally ``note_<lang>``
(the same note in another language, such as ``note_zh``), and named by its ``update``, the id of its note on the
Change Notes page (the update's Unix time), once the upload is done: ``[1794521820]``. The next upload's is
``[next]`` (at the top). ``check`` reads the public Change Notes page and compares each ``note`` with its release, and
fails on a note newer than every release.

The description can carry the changelog through built-in placeholders, filled from the ``changes`` file and never
listed in ``vars``: ``{{changes}}`` renders the uploaded releases, newest first, as a BBCode list, each item its date
(its ``update`` in UTC, ``YYYY-MM-DD``) in bold, then its ``note`` with its line breaks kept; ``{{changes_<lang>}}``
renders each release's ``note_<lang>`` instead (``{{changes_zh}}``: ``note_zh``), so a language's half never shows
English, and every release then needs that note, ``[next]`` included. ``[next]`` is left out: it has no date before
its upload, and the description is pasted after the upload, once ``[next]`` is renamed to its id, so the live page and
the files match before and after. With ``changes_shown = N`` both render only the newest N uploaded releases; the
older ones stay in the changes file and on the Change Notes page, and the template can say so in its own words.
Steam keeps a description of at most ``MAX_DESCRIPTION`` bytes; ``check`` counts the rendered description as
``description_size`` does, with ``[next]`` counted as uploaded (so with ``changes_shown`` the release it pushes out is
not counted), and fails before the upload whose description would not fit.

  python -m modkit.core.workshop check <item.toml> [--offline]   validate, then compare with the live page
  python -m modkit.core.workshop render <item.toml>              the filled description, to paste (UTF-8)
  python -m modkit.core.workshop note <item.toml>                the newest release's change note, to paste (UTF-8)
  python -m modkit.core.workshop status <id> [<id> ...]          title, visibility, dates and counts per item

``check`` exits 0 when everything matches, 1 on a problem or a mismatch, 2 on a usage or network error.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import tomllib
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from modkit.core import paths

API_URL = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"
CHANGELOG_URL = "https://steamcommunity.com/sharedfiles/filedetails/changelog/{id}"  # public: no sign-in
USER_AGENT = "warno-modkit"
# Steam's limits on an item's page.
MAX_TITLE = 128
# Steamworks' k_cchPublishedDocumentDescriptionMax, "the maximum size in bytes that a Workshop item description can
# be" (partner.steamgames.com/doc/api/ISteamRemoteStorage, constants). Steam keeps the description with CRLF line
# breaks, as GetPublishedFileDetails returns it: description_size counts it so.
MAX_DESCRIPTION = 8000
MAX_PREVIEW_BYTES = 1048576
PREVIEW_SUFFIXES = (".jpg", ".jpeg", ".png", ".gif")
VISIBILITY = {0: "public", 1: "friends-only", 2: "private", 3: "unlisted"}
# Fields only reported, never a mismatch.
REPORT_ONLY = ("visibility", "gallery", "pending", "older notes")
# What `status` prints, in this order, when the API returns it.
STATUS_COUNTS = ("file_size", "subscriptions", "lifetime_subscriptions", "favorited", "views")
VARS_TABLE = "[workshop.vars]"
ROOT_MARKERS = (".git", "modkit.repo.toml")  # a folder holding either is a repository root

PLACEHOLDER = re.compile(r"\{\{([A-Za-z_]\w*)\}\}")
BRACES = re.compile(r"\{\{.*?\}\}")
_FIELDS = {"id": int, "mod_name": str, "title": str, "description": str, "preview": str, "gallery": list,
           "vars": list}
_OPTIONAL = {"changes": str, "changes_shown": int}
NEXT = "next"  # the changes file's table for the next upload's note
# The built-in placeholders, filled from the changes file: {{changes}} (each release's note) and {{changes_<lang>}}
# (its note_<lang>); group 1 is the language, None for note.
CHANGES_PLACEHOLDER = re.compile(r"changes(?:_(\w+))?")
_NOTE_KEY = re.compile(r"note(?:_(\w+))?")  # a release's keys: note and note_<lang>
# The change note WARNO's upload writes, as the Change Notes page shows it: the game build and Config.ini's Version.
DEFAULT_NOTE = re.compile(r"Game Version = \d+\nMod Version = \d+")
# A note on the Change Notes page: <p id="<update>">text</p>, newest first.
_PAGE_NOTE = re.compile(r'<p id="(\d+)">(.*?)</p>', re.S)
_BBCODE_TAG = re.compile(r"\[/?\*?\w*(?:=[^\]]*)?\]")
_HTML_TAG = re.compile(r"<[^>]+>")


class FetchError(RuntimeError):
    """Steam's answer is not the expected JSON."""


class MissingVars(ValueError):
    """``render`` found placeholders that ``[workshop.vars]`` of ``modkit.local.toml`` gives no value."""


@dataclass(frozen=True)
class Release:
    """One upload's change note: ``note`` is its text for the Change Notes page, ``update`` its note's id there (None
    until it is uploaded) and ``translations`` its ``note_<lang>`` texts, as (lang, text) pairs in the file's order."""
    note: str
    update: int | None = None
    translations: tuple[tuple[str, str], ...] = ()

    def text(self, lang: str | None = None) -> str | None:
        """``note``, or with ``lang`` its ``note_<lang>``; None when the release has no such note."""
        return self.note if lang is None else dict(self.translations).get(lang)


@dataclass(frozen=True)
class Item:
    path: Path
    id: int
    mod_name: str
    title: str
    template: str
    preview: Path
    gallery: tuple[Path, ...]
    vars: tuple[str, ...]
    description: Path  # the template's file; ``template`` is "" when it is missing
    changes: Path | None = None  # the change notes' file, when the toml names one
    releases: tuple[Release, ...] = ()  # read from ``changes``; () when it is missing
    changes_shown: int | None = None  # the changelog shows only the newest this many uploaded releases; None: all


@dataclass(frozen=True)
class Diff:
    field: str
    ok: bool
    detail: str


def repo_root(path) -> Path | None:
    """The nearest folder holding ``path`` (resolved) that has one of ``ROOT_MARKERS``; None when there is none."""
    start = Path(path).resolve()
    for folder in [start.parent, *start.parent.parents]:
        if any((folder / m).exists() for m in ROOT_MARKERS):
            return folder
    return None


def load_item(path) -> Item:
    """Read an ``item.toml``. Raises ``ValueError`` naming a missing, mistyped or unknown field, or a ``/`` path with
    no repository root above the toml; an absent toml raises ``OSError``. A missing description file reads as an empty
    template (``validate`` reports it)."""
    path = Path(path)
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    unknown = sorted(set(raw) - set(_FIELDS) - set(_OPTIONAL))
    if unknown:
        raise ValueError(f"{path.name}: unknown field(s) {', '.join(unknown)}")
    for name, kind in _FIELDS.items():
        if name not in raw:
            raise ValueError(f"{path.name}: missing field {name!r}")
        value = raw[name]
        if not isinstance(value, kind) or isinstance(value, bool):
            raise ValueError(f"{path.name}: {name!r} must be {kind.__name__}, not {type(value).__name__}")
        if kind is list and not all(isinstance(v, str) for v in value):
            raise ValueError(f"{path.name}: {name!r} must be a list of strings")
    for name, kind in _OPTIONAL.items():
        if name in raw and (not isinstance(raw[name], kind) or isinstance(raw[name], bool)):
            raise ValueError(f"{path.name}: {name!r} must be {kind.__name__}, not {type(raw[name]).__name__}")
    root = None

    def resolve(value: str) -> Path:
        nonlocal root
        if not value.startswith("/"):
            return path.parent / value
        root = root or repo_root(path)
        if root is None:
            raise ValueError(f"{path.name}: {value!r} is from the repository root, but no folder above "
                             f"{path.name} holds {' or '.join(ROOT_MARKERS)}")
        return root / value.lstrip("/")

    description = resolve(raw["description"])
    template = description.read_text(encoding="utf-8") if description.is_file() else ""
    changes = resolve(raw["changes"]) if "changes" in raw else None
    releases = load_changes(changes) if changes is not None and changes.is_file() else ()
    return Item(path=path, id=raw["id"], mod_name=raw["mod_name"], title=raw["title"], template=template,
                preview=resolve(raw["preview"]), gallery=tuple(resolve(g) for g in raw["gallery"]),
                vars=tuple(raw["vars"]), description=description, changes=changes, releases=releases,
                changes_shown=raw.get("changes_shown"))


def load_changes(path) -> tuple[Release, ...]:
    """The releases of a changes file, newest first: one table per release, named by its ``update`` (``[1794521820]``)
    or ``[next]`` for the next upload's, each holding ``note`` and any ``note_<lang>``. Raises ``ValueError`` naming
    the file and the first problem: not TOML, a section that is not a table holding ``note`` and nothing but
    ``note_<lang>`` beside it, an empty note, a name that is neither ``next`` nor a positive integer, ``next`` below
    the first, or updates not newest first."""
    path = Path(path)
    try:
        with open(path, "rb") as fh:
            raw = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path.name}: not TOML: {exc}") from None
    out, last = [], None
    for n, (name, r) in enumerate(raw.items(), 1):
        where = f"{path.name}: [{name}]"
        if not isinstance(r, dict) or "note" not in r or not all(_NOTE_KEY.fullmatch(k) for k in r):
            raise ValueError(f"{where}: write each release as a table holding note and any note_<lang>")
        for key, text in r.items():
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{where}: {key} must be a non-empty string")
        if name == NEXT:
            if n != 1:
                raise ValueError(f"{where}: only the first release may be [{NEXT}]")
            update = None
        elif not name.isdigit() or int(name) <= 0:
            raise ValueError(f"{where}: name a release by its note's id on the Change Notes page, or [{NEXT}]")
        else:
            update = int(name)
            if last is not None and update >= last:
                raise ValueError(f"{where}: not older than the release above it ([{last}])")
            last = update
        langs = tuple((_NOTE_KEY.fullmatch(k).group(1), v.strip("\r\n")) for k, v in r.items() if k != "note")
        out.append(Release(r["note"].strip("\r\n"), update, langs))
    return tuple(out)


def _rel(item: Item, p: Path) -> str:
    """``p`` as the toml would write it: from the toml's folder, else ``/`` and from the repository root."""
    try:
        return p.relative_to(item.path.parent).as_posix()
    except ValueError:
        pass
    root = repo_root(item.path)
    try:
        return "/" + p.resolve().relative_to(root).as_posix() if root is not None else p.as_posix()
    except ValueError:
        return p.as_posix()


# What ``validate`` finds, by a stable id: the line it writes, a field and ": " first. The values fill the {names}; a
# placeholder the line quotes, such as {{name}}, comes as a value, so a translation keeps the same {names}.
PROBLEMS = {
    "id-not-workshop": "id: {id} is not a Workshop item ID",
    "title-empty": "title: empty",
    "title-long": "title: {length} characters, over Steam's {limit}",
    "description-not-found": "description: {file} not found",
    "description-large": "description: {size} bytes, over Steam's {limit}",
    "preview-not-found": "preview: {file} not found",
    "preview-kind": "preview: {file} is not one of {kinds}",
    "preview-large": "preview: {size} bytes, over Steam's {limit}",
    "gallery-not-found": "gallery: {file} not found",
    "description-not-placeholder": "description: {text} is not a placeholder (write {example})",
    "description-not-in-vars": "description: {placeholder} is not in vars",
    "vars-built-in": "vars: {name} is built in (the changelog, from the changes file), not a var",
    "vars-unused": "vars: {name} is not used in the description",
    "changes-shown-low": "changes_shown: {shown}, write 1 or more (the newest releases the changelog shows)",
    "changes-shown-no-changelog": "changes_shown: the description shows no changelog ({changes} or {per_language})",
    "description-no-changes-file": "description: {placeholder} renders the change notes, but {file} names no changes "
                                   "file",
    "changes-not-found": "changes: {file} not found",
    "changes-no-note": "changes: [{release}] has no note_{language}, which {placeholder} shows",
}


@dataclass(frozen=True)
class Problem:
    """One problem ``validate`` finds: ``id`` a key of ``PROBLEMS`` and ``values`` its {names}."""
    id: str
    values: dict

    @property
    def field(self) -> str:
        """The item.toml field it is about, as its line starts."""
        return PROBLEMS[self.id].partition(": ")[0]

    @property
    def message(self) -> str:
        return PROBLEMS[self.id].format(**self.values)


def problems(item: Item) -> list[Problem]:
    """The problems found offline, in ``validate``'s order; ``[]`` when there are none."""
    out = []

    def found(id_: str, **values: object) -> None:
        out.append(Problem(id_, values))
    if item.id <= 0:
        found("id-not-workshop", id=item.id)
    if not item.title:
        found("title-empty")
    elif len(item.title) > MAX_TITLE:
        found("title-long", length=len(item.title), limit=MAX_TITLE)
    if not item.description.is_file():
        found("description-not-found", file=_rel(item, item.description))
    elif description_size(item.template) > MAX_DESCRIPTION:
        found("description-large", size=description_size(item.template), limit=MAX_DESCRIPTION)
    if not item.preview.is_file():
        found("preview-not-found", file=_rel(item, item.preview))
    else:
        if item.preview.suffix.lower() not in PREVIEW_SUFFIXES:
            found("preview-kind", file=_rel(item, item.preview), kinds=", ".join(PREVIEW_SUFFIXES))
        size = item.preview.stat().st_size
        if size > MAX_PREVIEW_BYTES:
            found("preview-large", size=size, limit=MAX_PREVIEW_BYTES)
    for g in item.gallery:
        if not g.is_file():
            found("gallery-not-found", file=_rel(item, g))
    used = PLACEHOLDER.findall(item.template)
    builtin = sorted({n for n in used if CHANGES_PLACEHOLDER.fullmatch(n)})
    for bad in BRACES.findall(item.template):
        if not PLACEHOLDER.fullmatch(bad):
            found("description-not-placeholder", text=bad, example="{{name}}")
    for name in sorted(set(used) - set(item.vars) - set(builtin)):
        found("description-not-in-vars", placeholder=f"{{{{{name}}}}}")
    for name in item.vars:
        if CHANGES_PLACEHOLDER.fullmatch(name):
            found("vars-built-in", name=repr(name))
        elif name not in used:
            found("vars-unused", name=repr(name))
    if item.changes_shown is not None:
        if item.changes_shown < 1:
            found("changes-shown-low", shown=item.changes_shown)
        if not builtin:
            found("changes-shown-no-changelog", changes="{{changes}}", per_language="{{changes_<lang>}}")
    if item.changes is None:
        for name in builtin:
            found("description-no-changes-file", placeholder=f"{{{{{name}}}}}", file=item.path.name)
    elif not item.changes.is_file():
        found("changes-not-found", file=_rel(item, item.changes))
    for name in builtin:
        lang = CHANGES_PLACEHOLDER.fullmatch(name).group(1)
        for r in item.releases:
            if lang is not None and r.text(lang) is None:
                found("changes-no-note", release=NEXT if r.update is None else r.update, language=lang,
                      placeholder=f"{{{{{name}}}}}")
    return out


def validate(item: Item) -> list[str]:
    """The problems found offline, one line each; ``[]`` when there are none. ``problems`` gives each by its id."""
    return [p.message for p in problems(item)]


def local_vars() -> dict[str, str]:
    """``[workshop.vars]`` of ``modkit.local.toml`` (found as ``modkit.core.paths`` finds it); ``{}`` when absent."""
    table = paths.local_config().get("workshop", {}).get("vars", {})
    if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
        raise ValueError(f"{paths.CONFIG_NAME}: {VARS_TABLE} must hold strings")
    return dict(table)


def changelog(item: Item, lang: str | None = None) -> str:
    """The uploaded releases, newest first, as a Steam BBCode list: one item per release, its date (its ``update`` in
    UTC, ``YYYY-MM-DD``) in bold, then its note (``note_<lang>`` with ``lang``), line breaks kept. ``[next]`` is left
    out, and with ``changes_shown`` every release after the newest that many; "" when no release is uploaded. Raises
    ``ValueError`` naming a shown release without the language's note."""
    rows = []
    shown = [r for r in item.releases if r.update is not None]
    for r in shown if item.changes_shown is None else shown[:max(item.changes_shown, 0)]:
        text = r.text(lang)
        if text is None:
            raise ValueError(f"[{r.update}] of {item.changes.name} has no note_{lang}")
        rows.append(f"[*][b]{_when(r.update)[:10]}[/b] {text}")
    return "[list]\n" + "\n".join(rows) + "\n[/list]" if rows else ""


def render(item: Item, values: dict[str, str]) -> str:
    """The description with every placeholder filled, without trailing newlines (the live page has none): the
    built-in ``{{changes}}`` and ``{{changes_<lang>}}`` by ``changelog``, the others from ``values``. Raises
    ``MissingVars`` naming each placeholder that has no value, and ``ValueError`` when a changelog cannot be rendered
    (no changes file, or a release without the language's note)."""
    used = set(PLACEHOLDER.findall(item.template))
    filled = {}
    for name in sorted(used):
        m = CHANGES_PLACEHOLDER.fullmatch(name)
        if m is None:
            continue
        if item.changes is None or not item.changes.is_file():
            raise ValueError(f"{{{{{name}}}}} renders the change notes, but there is no changes file")
        filled[name] = changelog(item, m.group(1))
    missing = sorted(n for n in used - set(filled) if n not in values)
    if missing:
        raise MissingVars("no value for " + ", ".join(f"{{{{{n}}}}}" for n in missing))
    filled = {**values, **filled}
    return PLACEHOLDER.sub(lambda m: filled[m.group(1)], item.template).rstrip("\r\n")


def description_size(text: str) -> int:
    """``text``'s size as Steam holds it against ``MAX_DESCRIPTION``: UTF-8 bytes, each line break as CRLF."""
    return len(text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))


def uploaded(item: Item) -> Item:
    """The item as it renders after its next upload: ``[next]`` given an id one second after the newest release's.
    The date of any id is ten characters, so the rendered size is the one the upload's description will have."""
    if not item.releases or item.releases[0].update is not None:
        return item
    newest = next((r.update for r in item.releases if r.update is not None), 0)
    return replace(item, releases=(replace(item.releases[0], update=newest + 1), *item.releases[1:]))


def _request(url: str, data: bytes | None = None) -> urllib.request.Request:
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    return urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")


def fetch(ids, *, opener=urllib.request.urlopen, timeout=20) -> list[dict]:
    """``response.publishedfiledetails`` for these item IDs, from Steam's keyless API. A network failure raises
    ``OSError``; an answer of another shape raises ``FetchError``."""
    ids = [int(i) for i in ids]
    if not ids:
        raise ValueError("no item IDs")
    form = [("itemcount", str(len(ids)))] + [(f"publishedfileids[{n}]", str(i)) for n, i in enumerate(ids)]
    with opener(_request(API_URL, urllib.parse.urlencode(form).encode("ascii")), timeout=timeout) as resp:
        body = resp.read()
    try:
        details = json.loads(body.decode("utf-8"))["response"]["publishedfiledetails"]
    except (ValueError, KeyError, TypeError) as exc:
        raise FetchError(f"unexpected answer from {API_URL}: {exc}") from None
    if not isinstance(details, list) or not all(isinstance(d, dict) for d in details):
        raise FetchError(f"unexpected answer from {API_URL}: publishedfiledetails is not a list of items")
    return details


def download(url: str, *, opener=urllib.request.urlopen, timeout=20) -> bytes:
    """The bytes served at ``url``."""
    with opener(_request(url), timeout=timeout) as resp:
        return resp.read()


def change_notes(page: str) -> list[tuple[int, str]]:
    """(update, text) of each change note on a Change Notes page, newest first, the text as shown (tags dropped,
    ``<br>`` as a line break)."""
    return [(int(i), html.unescape(_HTML_TAG.sub("", re.sub(r"<br\s*/?>", "\n", body))).strip())
            for i, body in _PAGE_NOTE.findall(page)]


def _plain(text: str) -> str:
    """A note as text to compare: BBCode tags dropped, each line stripped, blank lines dropped."""
    lines = _BBCODE_TAG.sub("", text.replace("\r\n", "\n")).split("\n")
    return "\n".join(ln.strip() for ln in lines if ln.strip())


def compare_changes(item: Item, notes: list[tuple[int, str]]) -> list[Diff]:
    """The live change notes (``change_notes``) against the item's releases. A release with ``update`` must have that
    note with its text; a note newer than every such release fails (an upload whose note is not kept, or still the
    game's default); older notes without a release are reported only, as is a release not uploaded yet."""
    out = []
    live = dict(notes)
    uploaded = [r for r in item.releases if r.update is not None]
    newest = uploaded[0].update if uploaded else 0
    for update, text in notes:
        if update <= newest:
            continue
        what = "the game's default note" if DEFAULT_NOTE.fullmatch(text) else repr(text[:60])
        out.append(Diff("changes", False, f"the note of {_when(update)} (update {update}) is {what}, newer than "
                                          f"every release in {_rel(item, item.changes)}"))
    bad = 0
    for r in item.releases:
        if r.update is None:
            continue
        if r.update not in live:
            bad += 1
            out.append(Diff("changes", False, f"[{r.update}] is not on the Change Notes page's first page"))
        elif _plain(live[r.update]) != _plain(r.note):
            bad += 1
            default = " (still the game's default)" if DEFAULT_NOTE.fullmatch(live[r.update]) else ""
            out.append(Diff("changes", False, f"[{r.update}]{default}: "
                                              f"{_first_difference(_plain(live[r.update]), _plain(r.note))}"))
    if uploaded and not bad:
        out.append(Diff("changes", True, f"{len(uploaded)} release(s) match their notes"))
    if item.releases and item.releases[0].update is None:
        out.append(Diff("pending", True, f"[{NEXT}] is not uploaded yet"))
    kept = {r.update for r in uploaded}
    older = [u for u, _ in notes if u < newest and u not in kept]
    if older:
        out.append(Diff("older notes", True, f"{len(older)} note(s) older than the newest release have none, not "
                                             f"checked"))
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _first_difference(live: str, local: str) -> str:
    a, b = live.split("\n"), local.split("\n")
    for n, (x, y) in enumerate(zip(a, b), 1):
        if x != y:
            return f"line {n} differs: live {x[:60]!r}, local {y[:60]!r}"
    return f"live has {len(a)} lines, local {len(b)}"


def compare(item: Item, live: dict, description: str | None, preview_bytes: bytes | None) -> list[Diff]:
    """The live item (one entry of ``fetch``) against the item: one ``Diff`` per field. ``description`` is the
    rendered description (None when it could not be rendered); ``preview_bytes`` the bytes served at the live
    ``preview_url`` (None when not downloaded). Only ``item`` is returned when the live item is not found."""
    result = live.get("result")
    if result != 1:
        return [Diff("item", False, f"{item.id} not found (result {result})")]
    if str(live.get("publishedfileid", item.id)) != str(item.id):
        return [Diff("item", False, f"the answer is for {live.get('publishedfileid')}, not {item.id}")]
    out = [Diff("item", True, f"{item.id} found")]

    title = live.get("title", "")
    if title == item.title:
        out.append(Diff("title", True, "matches"))
    else:
        reset = " (an upload reset it to mod_name)" if title == item.mod_name else ""
        out.append(Diff("title", False, f"live {title!r}{reset}, local {item.title!r}"))

    if description is None:
        out.append(Diff("description", False, "not compared: the description could not be rendered"))
    else:
        text = live.get("description", "").replace("\r\n", "\n")
        if text == description:
            out.append(Diff("description", True, f"matches ({len(text)} characters)"))
        else:
            out.append(Diff("description", False, _first_difference(text, description)))

    if not live.get("preview_url"):
        out.append(Diff("preview", False, "the live item has no preview_url"))
    elif preview_bytes is None:
        out.append(Diff("preview", False, "the live preview was not downloaded"))
    elif not item.preview.is_file():
        out.append(Diff("preview", False, f"{_rel(item, item.preview)} not found"))
    else:
        live_sha, local_sha = _sha(preview_bytes), _sha(item.preview.read_bytes())
        if live_sha == local_sha:
            out.append(Diff("preview", True, f"matches (sha256 {local_sha[:12]})"))
        else:
            out.append(Diff("preview", False, f"live sha256 {live_sha[:12]} ({len(preview_bytes)} bytes), local "
                                              f"{local_sha[:12]} ({item.preview.stat().st_size} bytes)"))

    vis = live.get("visibility")
    out.append(Diff("visibility", True, VISIBILITY.get(vis, f"unknown ({vis})")))
    out.append(Diff("gallery", True, f"not checked: the keyless API does not list the extra images; compare the "
                                     f"{len(item.gallery)} local ones with the item's page by eye"))
    return out


# --------------------------------------------------------------------------- CLI

def _advice(item: Item, diff: Diff, render_error: Exception | None) -> str:
    if diff.field == "description" and render_error is not None:
        if isinstance(render_error, MissingVars):
            return f"{render_error}: add it under {VARS_TABLE} in {paths.CONFIG_NAME}"
        return str(render_error)
    if diff.field in ("title", "description"):
        return (f"re-apply it on the item's \"Edit title & description\" page (every upload resets the title to "
                f"mod_name, {item.mod_name!r})")
    if diff.field == "changes" and "newer than every release" in diff.detail:
        update = re.search(r"\(update (\d+)\)", diff.detail).group(1)
        if item.releases and item.releases[0].update is None:
            return (f"paste the [{NEXT}] note (python -m modkit.core.workshop note {item.path.as_posix()}) over it on "
                    f"the item's Change Notes page, then rename [{NEXT}] to [{update}]")
        return f"add a [{update}] table for it at the top of {_rel(item, item.changes)}"
    if diff.field == "changes":
        return "paste the release's note over the live one on the item's Change Notes page"
    if diff.field == "preview":
        return (f"point PreviewImagePath in the installed mod's Config.ini at a copy of {_rel(item, item.preview)} "
                f"outside the mod folder, at a path without your user name, and upload again")
    return ""


def _line(diff: Diff, advice: str = "") -> str:
    mark = "info" if diff.field in REPORT_ONLY else ("ok" if diff.ok else "FAIL")
    return f"{mark:<4}  {diff.field}: {diff.detail}" + (f" -> {advice}" if advice else "")


def _when(stamp) -> str:
    return datetime.fromtimestamp(int(stamp), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check(args, opener) -> int:
    try:
        item = load_item(args.item)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"FAIL  {exc}")
        return 1
    print(f"{item.path.as_posix()}: {item.mod_name}, Workshop item {item.id}")
    problems = validate(item)
    try:
        values = local_vars()
    except ValueError as exc:
        problems.append(str(exc))
        values = {}
    try:
        description, render_error = render(item, values), None
    except ValueError as exc:
        description, render_error = None, exc
    size = None
    if description is not None:
        try:
            size = description_size(render(uploaded(item), values))
        except ValueError:  # [next] lacks a language's note: validate names it
            size = description_size(description)
        ahead = " once [next] is uploaded" if size != description_size(description) else ""
        if size > MAX_DESCRIPTION:
            problems.append(f"size: the description is {size} bytes{ahead}, over Steam's {MAX_DESCRIPTION} (UTF-8, "
                            f"line breaks as CRLF)")
    for p in problems:
        print(f"FAIL  {p}")
    if size is not None and size <= MAX_DESCRIPTION:
        print(f"ok    size: the description is {size} bytes{ahead}, of Steam's {MAX_DESCRIPTION}")
    if args.offline:
        if not problems:
            print(f"ok    offline: {len(item.vars)} var(s), {len(item.gallery)} gallery image(s), every file present")
        if isinstance(render_error, MissingVars):
            print(f"info  vars: {render_error}: add it under {VARS_TABLE} in {paths.CONFIG_NAME} to render or check "
                  f"online")
        return 1 if problems else 0
    try:
        live = fetch([item.id], opener=opener)
        live = live[0] if live else {"result": None}
        preview = None
        if live.get("result") == 1 and live.get("preview_url"):
            preview = download(live["preview_url"], opener=opener)
        page = None
        if live.get("result") == 1 and item.changes is not None and item.changes.is_file():
            page = download(CHANGELOG_URL.format(id=item.id), opener=opener).decode("utf-8", "replace")
    except (OSError, FetchError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    diffs = compare(item, live, description, preview)
    if page is not None:
        diffs += compare_changes(item, change_notes(page))
    for d in diffs:
        print(_line(d, "" if d.ok else _advice(item, d, render_error)))
    return 1 if problems or not all(d.ok for d in diffs) else 0


def _render(args) -> int:
    try:
        item = load_item(args.item)
        values = local_vars()
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        text = render(item, values)
    except MissingVars as exc:
        print(f"error: {exc}: add it under {VARS_TABLE} in {paths.CONFIG_NAME}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return _write(text)


def _note(args) -> int:
    try:
        item = load_item(args.item)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if not item.releases:
        print(f"error: {item.path.name} names no changes file with a release", file=sys.stderr)
        return 1
    return _write(item.releases[0].note)


def _write(text: str) -> int:
    buffer = getattr(sys.stdout, "buffer", None)
    if sys.stdout.isatty() or buffer is None:
        sys.stdout.write(text + ("\n" if sys.stdout.isatty() else ""))
    else:
        # Piped: the exact UTF-8 bytes, with no newline translation (Windows text mode would write CRLF).
        sys.stdout.flush()
        buffer.write(text.encode("utf-8"))
        buffer.flush()
    return 0


def _status(args, opener) -> int:
    try:
        details = fetch(args.ids, opener=opener)
    except (OSError, FetchError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    missing = 0
    by_id = {str(d.get("publishedfileid")): d for d in details}
    for i in args.ids:
        d = by_id.get(str(i), {})
        if d.get("result") != 1:
            missing += 1
            print(f"{i}: not found (result {d.get('result')})")
            continue
        print(f"{i}: {d.get('title', '')}")
        vis = d.get("visibility")
        print(f"  visibility: {VISIBILITY.get(vis, f'unknown ({vis})')}")
        for key, label in (("time_created", "created"), ("time_updated", "updated")):
            if d.get(key) is not None:
                print(f"  {label}: {_when(d[key])}")
        for key in STATUS_COUNTS:
            if d.get(key) is not None:
                print(f"  {key}: {d[key]}")
    return 1 if missing else 0


def main(argv: list[str] | None = None, *, opener=urllib.request.urlopen) -> int:
    ap = argparse.ArgumentParser(prog="python -m modkit.core.workshop", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="validate an item.toml, then compare it with the live page")
    p.add_argument("item", type=Path)
    p.add_argument("--offline", action="store_true", help="validate only")
    p = sub.add_parser("render", help="print the filled description, to paste")
    p.add_argument("item", type=Path)
    p = sub.add_parser("note", help="print the newest release's change note, to paste")
    p.add_argument("item", type=Path)
    p = sub.add_parser("status", help="title, visibility, dates and counts of live items")
    p.add_argument("ids", nargs="+", type=int)
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    if args.cmd == "check":
        return _check(args, opener)
    if args.cmd == "render":
        return _render(args)
    if args.cmd == "note":
        return _note(args)
    return _status(args, opener)


if __name__ == "__main__":
    sys.exit(main())
