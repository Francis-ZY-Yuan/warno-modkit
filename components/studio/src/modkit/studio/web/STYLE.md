# The studio's look

A staff map table. The work lies on an olive drab table; the map is a sheet with its coordinates in the margin; what
asks the modder to decide is a slip of pale paper laid on top; a yellow grease pencil marks what is selected,
proposed or noted. Everything else stays quiet.

`theme.css` holds the tokens and nothing else. `style.css` holds every rule and uses the tokens. Add a colour or a
type size in `theme.css` or not at all. Both are plain CSS: no build step, and nothing fetched from elsewhere.

## Tokens

| Token | For |
| --- | --- |
| `--well` | The darkest ground: fields, the map's surround, the flow's track, the top bar |
| `--table` | The page |
| `--panel`, `--raised` | A strip or a list item; a button, a menu, the selected item |
| `--line`, `--edge` | A divider; the border of something you can press or type in |
| `--ink`, `--ink-dim` | Text; labels and help |
| `--paper`, `--paper-well`, `--paper-line`, `--paper-ink`, `--paper-dim`, `--paper-ok/-bad/-caution` | The same roles on paper |
| `--mark`, `--mark-ink`, `--mark-wash` | The grease pencil, the text on it, and a tint of it for a selected row |
| `--friend`, `--foe`, each with `-fill` and `-deep` | The player and the enemy: the line, the fill, the dark ground of a unit box |
| `--arrival` | Units on their way in |
| `--ok`, `--bad`, `--caution` | Passed; failed or missing; works, but look at it |
| `--face` | Names, headings, controls, column heads, figures |
| `--text` | Sentences, and everything the modder types |
| `--size-s` to `--size-xxl` | 12, 13, 16, 20 and 30 px. 13 is the default; 30 is for the start screen's title |
| `--gap-2`, `--gap-4`, `--gap-5` | 8, 20 and 32 px |
| `--round`, `--lift` | The one corner radius; the one shadow, only for what lies on top of the table |
| `--map-light` | The filter that makes the stock map picture light enough to plan on. Use it on every map picture |
| `--strip`, `--left`, `--right` | Layout. `js/layout.js` sets `--strip` |

## Components

| Class | What it is |
| --- | --- |
| `button`, `.go`, `.on`, `.bare` | A control; the one main action of a panel; a switched-on toggle; a quiet action in a row or a heading |
| `.paper` | A slip. Inside it the fields, buttons, `.dim`, `.ok`, `.bad` and `.caution` take their paper colours by themselves. `dialog`, an open `.prop` and the comment note are paper without the class |
| `.page`, `h2`, `h3` | A tab's sheet, its title, its sections |
| `h5` | A panel's heading |
| `.row`, `.pair`, `.btns` | A label and its field; two fields side by side; a line of buttons |
| `table`, `td.num`, `td.act`, `td.key`, `tr.on` | A ledger: the fields show their border on hover. A number; the remove button; a token; the selected row |
| `.add` | The dashed "add one" field under a table |
| `.combo`, `.unitpick`, `#chooser` | A unit field, and the sheet it opens: the hierarchy of side, nation and division (`.branches`), the game's kinds (`.unitkinds`), the units, and all that is known of one (`.detail`). `unitField()` in `js/combo.js` makes the field; use it wherever a unit is chosen. `js/chooser.js` |
| `.beat`, `.layer` | An entry and a switch in the left column |
| `.lost` | A name in the design with no place on the map yet, in the list of places. `js/places.js` |
| `.card`, `.who`, `.about` | A unit's picture or "No picture", then its name over its symbol, kind and id. `card()` and `about()` in `js/units.js` make them; show a unit this way wherever there is one |
| `#route`, `.tabs`, `.standing` | The eight steps, each with its state in a word and its reason; under them the open step's reason in full. `js/route.js` |
| `table.design`, `tbody.advised`, `.advice` | Rows of the design, one `tbody` each, with a second line for what the checks advise. Advice is `--caution`, never `--bad`: a build does not wait for it |
| `.glance` | The phases side by side, wider the longer they last; a block is dragged to move its phase: `.moving`, and `.before` or `.after` on the one it would stand next to |
| `.sentences`, `.quarters`, `.under` | A list of sentences to write in; two columns of sections; what stands under a table |
| `.kinds`, `.needs` | A choice of two; what Ship asks for, there or missing |
| `.oob`, `.group`, `.grouphead` | A force of the design's order of battle, a group in it, and their names. `js/oob.js`; read from the build, without fields, `js/built.js` |
| `.arrivals`, `.beats`, `.settings` | The arrivals; the beats of a recipe, the open one with its form; a form of `.row`s, on a page and in the inspector alike. `js/arrivals.js`, `js/beats.js` |
| `.waveunits`, `.stops`, `.said-here` | A wave's units; its route, stop by stop; a text written where it is used, over its token |
| `.unitid` | The small id behind a unit's name in a sentence: `readable()` in `js/units.js` |
| `.prop`, `.prop.done` | A proposal, open or settled; in `#questions`, what the agent asks |
| `.count` | How many wait for the modder, in a heading or on a button |
| `.slip` | Paper that opens under a control of the top bar: `slip()` in `js/popover.js` makes and places it |
| `.one`, `.thread`, `.said`, `.said.ai` | A comment in the list; its thread, and who said what |
| `.steps`, `.panel`, `.acts` | The steps of a trial, the one shown, and its buttons: one `.go`, the next thing to do |
| `.verdicts`, `details` | Rows of pass, fail or note: failures in sight, the rest folded |
| `.playsheet`, `.look` | The play sheet, the only thing that prints, and a line of it |
| `.asked`, `.choose`, `.free` | The debrief: a question with its buttons and note; buttons of which one or none is on; a long answer |
| `.facts`, `.at`, `.busy` | Names and values; a time beside a name; a step that runs |
| `.oplist`, `.thumb`, `.newop` | The start screen's list, a map picture in it, the slip for a new Operation |
| `.notice`, `.toast`, `.check` | Something to know before starting; something that went wrong; a failed check |
| `#version`, `#agent` | The three game builds (`js/version.js`) and the agent's connection (`js/agent.js`), each with its slip |
| `svg .frame .grid .tickmark .gridnum` | The map's margin, drawn by `sheetFrame` in `js/shapes.js` |
| `svg .mark`, `.away`, `.ghostmark` | A mark of the plan in its style's colour: `--c`, `--t` for words, `--u` for its size. `away`: selected, but not in this phase; `ghostmark`: proposed. `js/markshapes.js` |
| `svg .stockzone` | A zone of the map itself that the plan names; it cannot be edited |
| `.kit`, `.planbar` | The palette beside the map's tools, and the phases under the map. `js/plan.js` |
| `svg .handle`, `.reach` | What a finger can drag on the map: a small mark over a 26 px square. `handle()` in `js/shapes.js` |
| `svg .cut .unplayed .allowed .offer` | The playable area, the ground outside it, the areas a map allows, and the one a click would take |
| `.areas`, `.area`, `.spot` | The list of those areas beside the map (`js/areas.js`): a row each, with its place on a small map. It is chosen, never dragged |
| `svg .player .enemy .arrival .proposed .sel .ref` | Whose it is and its state, on a `.zone`, `.route`, `.head` or `.unit` |

## Words

Every word the page shows has a key in `i18n/en.json`, the source, and in each other language's file.

- In a script: `t('phase.add')`, with values `t('agent.seen.hours', { name, n })`, with elements inside `pieces(key, { name: h('b', …) })`
  (`js/i18n.js`). A literal in its place fails `tests/test_i18n.py`.
- Never build a sentence from pieces, and never lower-case or pluralise in a script: give the whole sentence a key. A text that
  changes with a number is `{"one": …, "other": …}` and goes by the value `n`.
- Call `t()` while drawing, never in a constant of a module: the language changes without a reload. What is drawn once, or
  read from the server in a language, listens with `onLanguage()`.
- A number, a time and a list go through `t()`, `moment()` and `listed()`. A game build is a name: pass it as a string.
- What the server says goes through `told()`. It finds the message in `i18n/server.en.json` by its English, so a new or changed
  message of the server is changed there too; one it lacks is shown in English.
- A column is as wide as its longest language needs: check 820 px in each.

Body classes from `js/layout.js`: `two-rows` (below 1400 px), `narrow` (1100), `stack` (1000), `drawer` (900),
`left-shut`, `right-shut`, and `off-map` on every step but the map, which alone has the left column. A `.page` narrower than 700 px has its own rules in a container query. `.long` and `.short`
are two wordings of one label; below 900 px the top bar shows the short one.

## Do

- Use one `.go` in a panel: the thing the modder came to do.
- Write sentence case and whole sentences. An empty place says what goes there and how to add it.
- Say a state in words as well as in colour.
- Open a list to pick from with `hold(true)` and close it with `hold(false)` (`js/store.js`), or a redraw takes it away.
- Give a control a `data-key`: it keeps the focus over a redraw, and comments are pinned to it.
- Put news from the server in the state with `updateQuietly`: it redraws the bar, the proposals and the comments, and no field.
- Check 818, 1280 and 1920 px wide.

## Do not

- Use `--mark` for decoration, or blue and red for anything but the two sides.
- Put paper on paper, or use it for something that asks nothing.
- Add a second radius, a second shadow, a gradient, capitals for a label, or a monospace face outside `pre`.
- Rename or remove an id, a `data-*` attribute or a wrapper without need: comments and tests find elements by them.
