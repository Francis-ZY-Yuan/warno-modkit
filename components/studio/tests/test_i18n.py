"""The page's words: every one from a catalogue, every catalogue whole, and the server's messages as they are written."""
import ast
import functools
import itertools
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import NamedTuple

import modkit.ops.operation
from modkit.core import workshop
from mock_api import WEB

I18N = WEB / "i18n"
OPERATION = Path(next(iter(modkit.ops.operation.__path__)))   # the document and its checks, whose messages the server sends
WORKSHOP = Path(workshop.__file__)   # the Workshop item's checks, whose problems the ship step sends by id
SCRIPTS = sorted((WEB / "js").glob("*.js"))
LANGUAGES = sorted(p.stem for p in I18N.glob("*.json") if not p.name.startswith("server."))
PLACE = re.compile(r"\{(\w+)\}")


def catalogue(name: str) -> dict:
    return json.loads((I18N / f"{name}.json").read_text("utf-8"))


def forms(text: str | dict[str, str]) -> list[str]:
    return list(text.values()) if isinstance(text, dict) else [text]


def places(text: str | dict[str, str]) -> set[str]:
    return {name for form in forms(text) for name in PLACE.findall(form)}


# --------------------------------------------------------------------------- the literals of a script

class Literal(NamedTuple):
    line: int
    text: str        # a template's fixed parts, with {} for each value
    shown: bool      # where it stands, the page shows it
    compared: bool   # a value and not words: beside === or !==, a class, a selector, an index


TOKEN = re.compile(r"""(?P<space>\s+|//[^\n]*|/\*.*?\*/)|(?P<string>'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*")|(?P<tick>`)
    |(?P<word>[A-Za-z_$][\w$]*|\d[\w.]*)|(?P<op>===|!==|=>|\?\.|\?\?|&&|\|\||[^\s\w])""", re.S | re.X)
REGEX = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/\w*")
COLON = re.compile(r"\s*:")
TEXT_PROPS = {"title", "placeholder", "aria-label", "alt", "label"}
# The calls that show what they are given, and from which argument on.
SHOWING = {"h": 2, "s": 2, "button": 0, "row": 0, "toast": 0, "confirm": 0, "prompt": 0, "Error": 0, "append": 0, "words": 99}
SELECTING = {"closest", "querySelector", "querySelectorAll", "matches"}
ONLY_FIRST = {"button", "toast", "confirm", "Error"}


@functools.cache
def literals(source: str) -> list[Literal]:
    """Every string and template of a script, with whether it stands where the page shows it."""
    found: list[Literal] = []
    stack: list[list] = []    # [bracket, callee, argument, property]
    before = ["", ""]         # the last two tokens
    pending: list[int] = []   # a literal that waits for the next token: is it compared?

    def shown() -> bool:
        for bracket, callee, argument, prop in reversed(stack):
            if bracket == "{":
                return prop in TEXT_PROPS
            if bracket == "[" and callee:   # an index
                return False
            if bracket == "(" and callee:
                first = SHOWING.get(callee)
                return first is not None and (argument == first if callee in ONLY_FIRST else argument >= first)
        return False

    def step(token: str) -> None:
        for i in pending:
            if token in ("===", "!=="):
                found[i] = found[i]._replace(compared=True)
        pending.clear()
        before[:] = [before[1], token]

    def read(at: int, stop: str | None) -> int:
        while at < len(source):
            if source[at] == "/" and source[at + 1] not in "/*" and not re.fullmatch(r"[\w$]+|[)\]]|literal", before[1]):
                at = REGEX.match(source, at).end()
                step("literal")
                continue
            m = TOKEN.match(source, at)
            kind, token = m.lastgroup, m.group()
            if kind == "space":
                at = m.end()
                continue
            line = source.count("\n", 0, at) + 1
            inside = stack[-1] if stack else ["", "", 0, ""]
            compared = bool(before[1] in ("===", "!==") or inside[3] == "class" or inside[1] in SELECTING
                            or (inside[0] == "[" and inside[1]))
            if kind == "string":
                is_key = bool(stack) and stack[-1][0] == "{" and COLON.match(source, m.end()) and before[1] in "{,"
                if is_key:
                    stack[-1][3] = token[1:-1]
                else:
                    found.append(Literal(line, token[1:-1], shown(), compared))
                step("literal")
                if not is_key:
                    pending.append(len(found) - 1)
                at = m.end()
                continue
            if kind == "tick":
                at, parts, here = at + 1, [], shown()
                while source[at] != "`":
                    if source.startswith("${", at):
                        parts.append("{}")
                        stack.append(["${", "", 0, ""])
                        before[:] = ["", "("]
                        at = read(at + 2, "}")
                        stack.pop()
                    else:
                        size = 2 if source[at] == "\\" else 1
                        parts.append(source[at:at + size])
                        at += size
                found.append(Literal(line, "".join(parts), here, compared))
                step("literal")
                at += 1
                continue
            at = m.end()
            if token == stop and stack[-1][0] == "${":
                return at
            if token in "([{" and kind == "op":
                stack.append([token, before[1] if token in "([" and re.fullmatch(r"[\w$]+", before[1]) else "", 0, ""])
            elif token in ")]}" and kind == "op":
                stack.pop()
            elif token == "," and stack:
                stack[-1][2] += 1
                stack[-1][3] = ""
            elif kind == "word" and stack and stack[-1][0] == "{" and before[1] in ("{", ",") and COLON.match(source, at):
                stack[-1][3] = token
            step(token)
        return at

    read(0, None)
    return found


CLASSES = set(re.findall(r"\.([a-z][\w-]*)", (WEB / "style.css").read_text("utf-8")))
# What is written with letters and is nobody's language: names, units, keys of the keyboard, of the document and of the API.
NAMES = {"WARNO Studio", "Claude Desktop", "Claude Code", "CONTENTS", "profile()", "px", "warno-studio",
         "Enter", "Escape", "Delete", "Backspace", "Content-Type", "Array", "Points", "Units", "x", "y", "c",
         "{} · WARNO Studio", "x {}, y {}", "{} × {} px", "{} B", "{} KB", "{} MB", "{}×", "×{}", "x {}", "{}px {}px",
         "English", 'claude mcp add --transport stdio warno-studio -- "{}" {}', "all",
         "  operation.json", "    __init__.py", "{} {}", "{}/"}


def is_words(literal: Literal) -> bool:
    """Words for the modder: a sentence or a capitalised word anywhere, and any word where the page shows it."""
    text = literal.text
    if text in NAMES or literal.compared or not re.search(r"[^\W\d_]", text.replace("{}", "")):
        return False
    if re.search(r"[<>#=\[\]]|^\.|://|^\s*[\w.{}-]+/[\w./{}-]*$|^M[\d{ -]|^Arrow|^Page|url\(|\w\(", text):   # markup, selectors, paths, keys
        return False
    words = [w for w in text.replace("{}", " ").split() if re.search(r"[^\W\d_]", w)]
    if all(w in CLASSES for w in words) and not literal.shown:
        return False
    sentence = len(words) > 1 and bool(re.search(r"[^\W\d_]{2,} [^\W\d_{]|[^\W\d_]{2,} \{\}|\{\} [^\W\d_]{2,}", text))
    return literal.shown or sentence or bool(re.match(r"[A-Z][a-z]+", text))


class TestCatalogues(unittest.TestCase):
    def setUp(self):
        self.js = {path.name: path.read_text("utf-8") for path in SCRIPTS}

    def test_every_word_the_page_shows_is_in_the_catalogue(self):
        """A text in a script is a key: ``t('...')``. See NAMES for what is nobody's language."""
        loose = [f"{name}:{x.line}: {x.text!r}" for name, text in self.js.items() for x in literals(text) if is_words(x)]
        self.assertEqual(loose, [])

    def test_the_rule_finds_words(self):
        """The test above is worth what its rule catches."""
        for source in ("h('p', {}, 'nothing yet')", "h('b', {}, on ? 'yes' : t('no'))", "button('remove', f)", "toast(`Gone: ${x}`)",
                       "h('i', { title: 'remove' })", "const A = { b: 'Not started' };", "edit(`Move point ${p.id}`, f)",
                       "f('say it ' + x)"):
            self.assertTrue([x for x in literals(source) if is_words(x)], source)
        for source in ("h('p', { class: 'dim' }, t('a.b'))", "x.closest('svg, select')", "if (a === 'Wave') f();", "h('li', { role: 'option' })",
                       "button(t('a'), f, on ? 'beat on' : 'beat')", "s('path', { d: `M${x} 0L10 5` })", "text.replace(/ it's a /, '')"):
            self.assertEqual([x for x in literals(source) if is_words(x)], [], source)

    def test_every_key_is_there_and_used(self):
        keys, used = set(catalogue("en")), set()
        for name, text in self.js.items():
            for x in literals(text):
                if "{}" in x.text:
                    shape = re.compile(re.escape(x.text).replace(r"\{\}", ".+"))
                    used |= {key for key in keys if "." in x.text and shape.fullmatch(key)}
                elif x.text in keys:
                    used.add(x.text)
            for key in re.findall(r"\b(?:t|pieces|has)\('([^']+)'", text):
                self.assertIn(key, keys, name)
            for part in re.findall(r"\bt\(`([^`]+)`", text):
                shape = re.compile(re.sub(r"\\\$\\\{.+?\\\}", ".+", re.escape(part)))
                self.assertTrue(any(shape.fullmatch(key) for key in keys), f"{name}: {part}")
        self.assertEqual(sorted(keys - used), [])

    def test_every_script_imports_what_it_calls(self):
        exported = re.findall(r"^export (?:async )?(?:const|function) (\w+)", self.js["i18n.js"], re.M)
        for name, text in self.js.items():
            if name == "i18n.js":
                continue
            found = re.search(r"import \{ (.+?) \} from './i18n.js';", text)
            have = set(found.group(1).split(", ")) if found else set()
            body = re.sub(r"^import [^;]*;", "", text, flags=re.M)
            self.assertEqual({x for x in exported if re.search(rf"(?<![\w.$'/]){x}\(", body)} - have, set(), name)

    def test_no_text_is_taken_before_the_language_is_known(self):
        """A text kept in a constant would stay in the language the page opened in."""
        for name, text in self.js.items():
            for start in re.finditer(r"^(?:export )?(?:const|let) [^\n]*?=(?! *(?:async )?(?:\(|\w+ =>)).*?;[^\n]*$", text, re.M | re.S):
                self.assertNotRegex(re.sub(r"=>.*", "", start.group(), flags=re.S), r"\bt\(", name)

    def test_every_language_is_whole(self):
        self.assertIn("en", LANGUAGES)
        offered = re.search(r"export const LANGUAGES = \{(.+?)\};", self.js["i18n.js"]).group(1)
        self.assertEqual(sorted(re.findall(r"'?([\w-]+)'?: \{ name", offered)), LANGUAGES)
        for part, language in itertools.product(("", "server."), LANGUAGES):
            source, other = catalogue(f"{part}en"), catalogue(part + language)
            self.assertEqual(list(other), sorted(source), part + language)
            for key, text in other.items():
                self.assertTrue(all(form.strip() for form in forms(text)), f"{language}: {key}")
                # A plural form may leave its number out: "one mark is".
                self.assertEqual(places(text) | {"n"}, places(source[key]) | {"n"}, f"{language}: {key}")
                if isinstance(text, dict):
                    self.assertIn("other", text, f"{language}: {key}")


# --------------------------------------------------------------------------- the server's messages

def fragments(text: str) -> list[str]:
    """The fixed parts of a message that have words in them."""
    return [part.strip() for part in re.split(r"\{\w+\}", text) if re.search(r"[A-Za-z]{2,}", part)]


# Loads i18n.js with the catalogues from disk, and prints what it makes of each message.
NODE = """
import fs from 'node:fs';
const [web, messages] = process.argv.slice(1);
globalThis.document = { documentElement: {} };
globalThis.fetch = async url => ({ ok: true, json: async () => JSON.parse(fs.readFileSync(`${web}/${url}`, 'utf-8')) });
const { setLanguage, told, toldBy } = await import(`data:text/javascript,${encodeURIComponent(fs.readFileSync(`${web}/js/i18n.js`, 'utf-8'))}`);
await setLanguage('zh-Hans');
const { said, problems } = JSON.parse(messages);
console.log(JSON.stringify([said.map(told), problems.map(([id, values]) => toldBy(id, values))]));
"""


# What the server puts together from pieces, such as "3 deck cards", so that no string of it has the whole.
COMPOSED = """brief.both built.unitsCards count.cards count.rows design.noLoss design.noWin error.codeChanged error.package
fault.arrivalKindOwn fault.cutTilesNear find.seen.no find.seen.no.note find.seen.wrong find.seen.wrong.note phases.oe phases.pe
phases.po sheet.enemys sheet.objective.clock sheet.saysDefeat sheet.saysVictory sheet.wave.enemy sheet.wave.friendly sheet.yours
texts.code texts.code.one texts.ready trial.codeAsk wrap.saysDefeat wrap.saysVictory""".split()


class TestServerMessages(unittest.TestCase):
    """The page knows a message of the server by its English in ``server.en.json``, so that has to be what is sent."""

    def test_every_message_is_one_the_server_writes(self):
        said = []
        for path in sorted([*WEB.parent.glob("*.py"), *OPERATION.glob("*.py"), WORKSHOP]):
            tree = ast.parse(path.read_text("utf-8"))
            docs = {id(node.body[0].value) for node in ast.walk(tree)
                    if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body
                    and isinstance(node.body[0], ast.Expr)}
            said += [re.sub(r"\s*\[\[[a-z0-9-]+\]\]", "", node.value) for node in ast.walk(tree)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs]
        source = "\n".join(said).lower()
        changed = [key for key, text in catalogue("server.en").items() if any(part.lower() not in source for part in fragments(text))]
        self.assertEqual(changed, COMPOSED, "the server no longer says this in these words: change server.*.json with it")

    def test_every_workshop_problem_is_there_by_its_id(self):
        """The ship step sends the Workshop item's problems by id (``workshop.PROBLEMS``): each is ``workshop.<id>``."""
        english = catalogue("server.en")
        self.assertEqual({key: text for key, text in english.items() if key.startswith("workshop.")},
                         {f"workshop.{id_}": text for id_, text in workshop.PROBLEMS.items()})

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_page_reads_them(self):
        cases = {
            "Not built yet": "还没有构建",
            "Geisa: 3 zones, 1 point, cut": "Geisa：3 个区域，1 个地点，已裁切",
            "Geisa: 0 zones, 1 point; draw the zones, or cut the map": "Geisa：0 个区域，1 个地点；请画出区域，或裁切地图",
            "Trial 2: the build failed": "第 2 次试玩：构建失败",
            "In build 3: player 4 units and 2 deck cards, enemy 1 unit. Changed since":
                "第 3 次构建中：玩家 4 个单位和 2 张卡，敌方 1 个单位。之后又有更改",
            "Missing: a build played to its end, the change note": "缺少：玩到结束的构建，更新说明",
            "A: the count must be 1 or more (and 2 more)": "A：数量必须至少为 1（另有 2 项）",
            "Enemy units appear at Road: 4× Tank, 2× Squad in Truck. They drive to Mill, then Hill. A hint reads “Look”.":
                "敌方单位出现在 Road：4× Tank，2× Squad（搭乘 Truck）。它们驶向 Mill，然后 Hill。会出现一条提示：“Look”。",
            "Hold on. It ends when: it is dark. If you do nothing: it ends.": "Hold on.结束条件：it is dark.如果你什么都不做：it ends.",
            "something no one translated: at all": "something no one translated: at all",
        }
        # The Workshop item's problems, by their ids; an id the catalogue lacks gives null, and the row reads as sent.
        problems = [
            ("workshop.title-long", {"length": 200, "limit": 128}, "title：200 个字符，超过 Steam 的上限 128"),
            ("workshop.description-not-in-vars", {"placeholder": "{{repo}}"}, "description：{{repo}} 不在 vars 中"),
            ("workshop.changes-no-note", {"release": "next", "language": "zh", "placeholder": "{{changes_zh}}"},
             "changes：[next] 没有 note_zh，而 {{changes_zh}} 要显示它"),
            ("workshop.no-such-problem", {}, None),
        ]
        sent = {"said": list(cases), "problems": [[id_, values] for id_, values, _ in problems]}
        done = subprocess.run(["node", "--input-type=module", "-e", NODE, WEB.as_posix(), json.dumps(sent)],
                              capture_output=True, encoding="utf-8", check=True, timeout=60)
        said, by_id = json.loads(done.stdout)
        self.assertEqual(dict(zip(cases, said, strict=True)), cases)
        self.assertEqual(by_id, [zh for _, _, zh in problems])


if __name__ == "__main__":
    unittest.main()
