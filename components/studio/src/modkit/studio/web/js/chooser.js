// The unit chooser: a sheet that opens under a unit field. Left the hierarchy, side, nation, division; above the list
// the game's own kinds; then the units, and all that is known of the one under the pointer or the arrows. The
// hierarchy and the kinds are the filters, and they combine with what is typed. The whole list is read once.
import * as api from './api.js';
import { h, button } from './dom.js';
import { state, hold } from './store.js';
import { about, card, remember } from './units.js';
import { has, onLanguage, t, told } from './i18n.js';

const STEP = 80;   // rows drawn at a time
const NO_DIVISION = 'none';
const BLANK = { side: null, nation: null, division: null, category: null, carries: false, command: false, q: '' };

// ---- the list, read once for the life of the page

let stock = null;      // {units, byId, nations, divisions, sides, categories}
let reading = null;
let trouble = null;
onLanguage(() => { stock = null; reading = null; el?.remove(); el = null; part = {}; });   // the names, and the sheet's own words
export const unitIds = () => stock?.byId;

function read() {
  reading ??= Promise.all([api.units(), api.unitFacets()]).then(([units, facets]) => {
    const rank = new Map(facets.categories.map(({ id }, i) => [id, i]));
    const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true });
    const named = (list, group) => list.map(x => ({ ...x, name: has(`${group}.${x.id}`) ? t(`${group}.${x.id}`) : x.name }));   // those the server names in English only
    Object.assign(facets, { sides: named(facets.sides, 'alliance'), categories: named(facets.categories, 'category') });
    remember(units);
    for (const u of units) u.hay = `${u.id} ${u.label} ${u.name} ${u.name.replace(/[^\p{L}\p{N} ]/gu, '')}`.toLowerCase();
    units.sort((a, b) => (rank.get(a.category) ?? 99) - (rank.get(b.category) ?? 99) || byName(a, b));
    const keyed = list => new Map(list.map(x => [x.id, x]));
    stock = { units, byId: keyed(units), sides: facets.sides, nations: keyed(facets.nations), divisions: keyed([...facets.divisions].sort(byName)), categories: keyed(facets.categories) };
    trouble = null;
  }).catch(error => { trouble = error.message; reading = null; });   // read again the next time it opens
  return reading;
}

// ---- what is shown

const open = { f: BLANK, shown: [], drawn: 0, at: 0, options: null, anchor: null };
const lately = {};     // where the last unit of a side was looked for: the next one is often beside it
let el = null;         // the sheet, made once
let part = {};

const inDivision = (u, id) => (id === NO_DIVISION ? !u.divisions.length : u.divisions.some(d => d.id === id));
const passes = (u, f) => (!f.side || u.side === f.side) && (!f.nation || u.nation === f.nation) && (!f.division || inDivision(u, f.division))
  && (!f.category || u.category === f.category) && (!f.carries || u.carries) && (!f.command || u.command)
  && f.q.toLowerCase().split(/[\s_]+/).every(word => u.hay.includes(word));
const counted = (f, keysOf) => {
  const n = new Map();
  for (const u of stock.units) if (passes(u, f)) for (const key of keysOf(u)) n.set(key, (n.get(key) ?? 0) + 1);
  return n;
};

// The alliance a side of the Operation fights for: that of most of its units; else not the other side's; else the
// recipe's, whose player is NATO.
function allianceOf(side) {
  const { doc } = state;
  const of = who => {
    const ids = [...(doc?.forces?.[who] ?? []), ...(who === 'player' ? doc?.deck ?? [] : []), ...(doc?.marks ?? []).filter(m => m.side === who)].map(r => r.unit);
    const sides = ids.map(id => stock.byId.get(id)?.side).filter(Boolean);
    return sides.length ? (sides.filter(s => s === 'NATO').length * 2 >= sides.length ? 'NATO' : 'PACT') : null;
  };
  const other = { NATO: 'PACT', PACT: 'NATO' };
  return of(side) ?? other[of(side === 'enemy' ? 'player' : 'enemy')] ?? (side === 'enemy' ? 'PACT' : 'NATO');
}

function preset({ value, side, carriedBy }, q) {
  const beside = stock.byId.get(value || carriedBy);
  const place = beside ? { side: beside.side, nation: beside.nation } : lately[side] ?? { side: allianceOf(side) };
  return { ...BLANK, ...place, carries: carriedBy !== undefined, q };
}

// The rows of the hierarchy that are open: down to the place the filters name. Each has the filters it stands for.
function branches(f) {
  const rest = { ...f, side: null, nation: null, division: null };
  const n = { side: counted(rest, u => [u.side]), nation: counted(rest, u => [u.nation]), division: counted(rest, u => u.divisions.map(d => d.id)) };
  const here = stock.divisions.get(f.division);
  const nation = f.nation ?? here?.nation;
  const side = f.side ?? stock.nations.get(nation)?.side;
  const row = (level, id, label, count, to, opened) => ({ level, id, label, count: count ?? 0, to: { side: null, nation: null, division: null, ...to }, opened });
  const rows = [row(1, 'all', t('chooser.all'), [...n.side.values()].reduce((a, b) => a + b, 0), {})];
  for (const s of stock.sides) {
    rows.push(row(1, s.id, s.name, n.side.get(s.id), { side: s.id }, s.id === side));
    if (s.id !== side) continue;
    for (const c of stock.nations.values()) {
      if (c.side !== s.id) continue;
      rows.push(row(2, c.id, c.name, n.nation.get(c.id), { side: s.id, nation: c.id }, c.id === nation));
      if (c.id !== nation) continue;
      // A division may field units of other nations, so it stands alone as a filter.
      for (const d of stock.divisions.values()) if (d.nation === c.id) rows.push(row(3, d.id, d.name, n.division.get(d.id), { division: d.id }));
      const none = { side: s.id, nation: c.id, division: NO_DIVISION };
      rows.push(row(3, NO_DIVISION, t('chooser.noDivision'), counted({ ...rest, ...none }, () => [0]).get(0), none));
    }
  }
  const on = f.division ?? f.nation ?? f.side ?? 'all';
  return rows.map(r => ({ ...r, on: r.id === on }));
}

// ---- drawing

const points = u => (u.cost === null || u.cost === undefined ? '' : t('chooser.points', { cost: u.cost }));

function drawTree() {
  part.tree.replaceChildren(...branches(open.f).map((r, i) => h('div', {
    role: 'treeitem', id: `chooser-branch-${i}`, class: [`l${r.level}`, r.on && 'on', !r.count && 'none'].filter(Boolean).join(' '),
    'aria-level': r.level, 'aria-selected': String(r.on), 'aria-expanded': r.opened === undefined ? null : String(r.opened), onclick: () => filter(r.to),
  }, h('span', {}, r.label), h('small', {}, r.count))));
  const on = part.tree.querySelector('.on');
  if (on) part.tree.setAttribute('aria-activedescendant', on.id);
  on?.scrollIntoView({ block: 'nearest' });
}

function drawKinds() {
  const n = counted({ ...open.f, category: null }, u => [u.category]);
  const toggles = [...[...stock.categories.values()].map(c => [c.name, n.get(c.id) ?? 0, open.f.category === c.id, () => ({ category: open.f.category === c.id ? null : c.id })]),
    ...[['carries', t('chooser.carries')], ['command', t('chooser.command')]].map(([key, name]) => [name, counted({ ...open.f, [key]: true }, () => [0]).get(0) ?? 0, open.f[key], () => ({ [key]: !open.f[key] })])];
  // The buttons stay, so the one that was pressed keeps the focus.
  if (!part.kinds.children.length) part.kinds.append(...toggles.map((_, i) => h('button', { type: 'button', class: i === stock.categories.size ? 'apart' : null, onclick: () => filter(part.toggles[i][3]()) }, h('span'), h('small'))));
  part.toggles = toggles;
  toggles.forEach(([name, count, on], i) => {
    const b = part.kinds.children[i];
    b.firstChild.textContent = name;
    b.lastChild.textContent = count;
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', String(on));
    b.disabled = !count && !on;
  });
}

const option = (u, i) => h('li', { role: 'option', id: `chooser-unit-${i}`, class: [i === open.at && 'on', u.id === open.options.value && 'now'].filter(Boolean).join(' '), 'aria-selected': String(i === open.at),
  onpointermove: () => { if (i !== open.at) go(i, false); }, onclick: () => take(u.id) },
card(u), h('span', { class: 'who' }, h('b', {}, u.name), about(u.id, u, open.options.side)), h('span', { class: 'cost' }, points(u)));

function drawMore(until) {
  const { shown } = open;
  const rows = [];
  for (const end = Math.min(shown.length, Math.max(until, open.drawn + STEP)); open.drawn < end; open.drawn += 1) {
    const u = shown[open.drawn];
    // Best match first has no order of kinds to head.
    if (!open.f.q && u.category !== shown[open.drawn - 1]?.category) rows.push(h('li', { role: 'presentation', class: 'head' }, stock.categories.get(u.category)?.name ?? t('chooser.other')));
    rows.push(option(u, open.drawn));
  }
  part.list.append(...rows);
}

function drawDetail() {
  const u = open.shown[open.at];
  if (!u) { part.detail.replaceChildren(); return; }
  const facts = [[t('chooser.cost'), u.cost === null ? null : t('chooser.commandPoints', { cost: u.cost })], [t('chooser.nation'), stock.nations.get(u.nation)?.name ?? u.nation], [t('kind'), stock.categories.get(u.category)?.name],
    [t('chooser.command'), u.command && t('chooser.command.yes')], [t('transport'), u.carries && t('chooser.carries.yes')]];
  part.detail.replaceChildren(card(u), h('div', { class: 'who' }, h('b', {}, u.name), about(u.id, u, open.options.side)),
    h('dl', { class: 'facts' }, facts.filter(([, v]) => v).map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])),
    h('h5', {}, u.divisions.length ? t('chooser.fielded') : t('chooser.noDivision')),
    u.divisions.length > 0 && h('ul', {}, u.divisions.map(d => h('li', {}, h('span', {}, stock.divisions.get(d.id)?.name ?? d.id),
      h('small', {}, d.cards === null ? t('chooser.asTransport') : t('chooser.cards', { n: d.cards, each: d.per_card }))))) || '');
}

// The unit the arrows are on.
function go(i, scroll = true) {
  if (!open.shown.length) return;
  const was = part.list.querySelector('.on');
  was?.classList.remove('on');
  was?.setAttribute('aria-selected', 'false');
  open.at = Math.max(0, Math.min(open.shown.length - 1, i));
  if (open.at >= open.drawn) drawMore(open.at + 10);
  const row = document.getElementById(`chooser-unit-${open.at}`);
  row.classList.add('on');
  row.setAttribute('aria-selected', 'true');
  part.input.setAttribute('aria-activedescendant', row.id);
  if (scroll) row.scrollIntoView({ block: 'nearest' });
  drawDetail();
}

function drawList(unit) {
  const words = open.f.q.toLowerCase().trim();
  open.shown = stock.units.filter(u => passes(u, open.f));
  if (words) {
    const rank = u => { const [id, name] = [u.id.toLowerCase(), u.name.toLowerCase()]; return id === words || name === words ? 0 : id.startsWith(words) || name.startsWith(words) ? 1 : 2; };
    open.shown = open.shown.map(u => [rank(u), u]).sort((a, b) => a[0] - b[0]).map(([, u]) => u);
  }
  open.drawn = 0;
  part.list.replaceChildren();
  part.list.scrollTop = 0;
  part.input.removeAttribute('aria-activedescendant');
  drawMore(0);
  const { length } = open.shown;
  part.count.textContent = length ? t('chooser.count', { n: length }) : t('chooser.nothing');
  part.clear.hidden = Object.entries(BLANK).every(([key, none]) => open.f[key] === none);
  const i = unit ? open.shown.findIndex(u => u.id === unit) : -1;
  go(Math.max(0, i), false);
  // Rows out of sight have a guessed height, so the place is right only once those around it are drawn.
  const show = () => document.getElementById(`chooser-unit-${i}`)?.scrollIntoView({ block: 'center' });
  if (i > 0) { show(); requestAnimationFrame(() => requestAnimationFrame(show)); }
  if (length) return;
  drawDetail();
  const others = elsewhere();
  if (others) part.list.append(h('li', { role: 'presentation', class: 'nothing' }, button(t('chooser.elsewhere', { n: others }), widen)));
}

// What is typed may name a unit the other filters hide: Enter or the button drops them.
const elsewhere = () => (open.f.q ? counted({ ...BLANK, q: open.f.q }, () => [0]).get(0) ?? 0 : 0);
function widen() {
  filter({ ...BLANK, q: open.f.q });
  part.input.focus();
}

function filter(changes, unit) {
  open.f = { ...open.f, ...changes };
  drawTree();
  drawKinds();
  drawList(unit);
}

// ---- keys

function listKeys(e) {
  const move = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[e.key];
  if (move) { e.preventDefault(); if (stock) go(open.at + move); }
  else if (e.key === 'Enter' && !e.isComposing) {
    e.preventDefault();
    const typed = part.input.value.trim();
    if (stock && !open.shown.length) { if (elsewhere()) widen(); } else if (stock || (trouble && typed)) take(stock ? open.shown[open.at].id : typed);
  }
}

let ahead = '';
let aheadAt = 0;
function treeKeys(e) {
  if (!stock || e.ctrlKey || e.metaKey || e.altKey) return;
  const rows = branches(open.f);
  const i = rows.findIndex(r => r.on);
  const last = rows.length - 1;
  const parent = rows.slice(0, i).findLastIndex(r => r.level < rows[i].level);
  let to = { ArrowDown: Math.min(i + 1, last), ArrowUp: Math.max(i - 1, 0), Home: 0, End: last, ArrowRight: rows[i + 1]?.level > rows[i].level ? i + 1 : i, ArrowLeft: parent < 0 ? 0 : parent }[e.key];
  if (e.key === 'Enter') { e.preventDefault(); part.input.focus(); return; }
  if (to === undefined && e.key.length === 1) {
    ahead = e.timeStamp - aheadAt < 800 ? ahead + e.key.toLowerCase() : e.key.toLowerCase();
    aheadAt = e.timeStamp;
    const from = ahead.length > 1 ? i : i + 1;   // more letters may still mean this row
    const found = [...rows.keys()].map(k => (from + k) % rows.length).find(k => rows[k].label.toLowerCase().startsWith(ahead));
    to = found ?? i;
  }
  if (to === undefined) return;
  e.preventDefault();
  if (to !== i) filter(rows[to].to);
}

// ---- the sheet

function make() {
  part.input = h('input', { type: 'search', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'chooser-list', 'aria-label': t('chooser.search'), placeholder: t('chooser.type'), autocomplete: 'off', spellcheck: 'false',
    oninput: () => { if (stock) filter({ q: part.input.value.trim() }); }, onkeydown: listKeys });
  part.tree = h('div', { class: 'branches', role: 'tree', tabindex: 0, 'aria-label': t('chooser.tree'), onkeydown: treeKeys });
  part.kinds = h('div', { class: 'unitkinds', role: 'group', 'aria-label': t('kind') });
  part.list = h('ul', { id: 'chooser-list', role: 'listbox', 'aria-label': t('layer.Units'), onscroll: e => { if (stock && e.target.scrollHeight - e.target.scrollTop - e.target.clientHeight < 600) drawMore(0); } });
  part.detail = h('div', { class: 'detail' });
  part.count = h('span', { class: 'dim', role: 'status' });
  part.clear = button(t('chooser.clear'), () => { part.input.value = ''; filter(BLANK); part.input.focus(); }, 'bare');
  part.none = button(t('chooser.noUnit'), () => take(''), 'bare');
  part.wait = h('p', { class: 'wait' });
  el = h('div', { id: 'chooser', popover: 'auto', role: 'dialog', 'aria-label': t('combo.choose'), 'data-comment-free': true,
    onbeforetoggle: e => { if (e.newState === 'closed') closing(); } },
  h('div', { class: 'find' }, part.input, part.count, part.clear, part.none), part.kinds, part.tree, part.list, part.detail, part.wait);
  document.body.append(el);
  addEventListener('resize', () => el.hidePopover());
}

function closing() {
  hold(false);
  if (stock) { const { side, nation, division } = open.f; if (side || nation || division) lately[open.options.side] = { side, nation, division }; }
  open.anchor.setAttribute('aria-expanded', 'false');
  if (el.contains(document.activeElement)) open.anchor.focus({ preventScroll: true });   // before a redraw, which keeps the focus where it is
}

function take(id) {
  const { pick } = open.options;
  el.hidePopover();
  pick(id);
}

function place(anchor) {
  const box = anchor.getBoundingClientRect();
  const below = innerHeight - box.bottom - 12;
  el.style.left = `${Math.max(8, Math.min(box.left, innerWidth - el.offsetWidth - 8))}px`;
  el.style.top = `${below >= el.offsetHeight ? box.bottom + 4 : box.top - 12 >= el.offsetHeight ? box.top - el.offsetHeight - 4 : Math.max(8, innerHeight - el.offsetHeight - 8)}px`;
}

export const isOpenFor = anchor => Boolean(el?.matches(':popover-open')) && open.anchor === anchor;

// `options`: value, the unit there is; side, the one of the Operation it is for; clear, whether it may be none;
// carriedBy, for a transport: the unit it carries; pick(id). `q` is what was typed to open it.
export async function choose(anchor, options, q = '') {
  if (!el) make();
  open.anchor = anchor;
  open.options = options;
  part.input.value = q;
  part.none.hidden = !(options.clear && options.value);
  hold(true);
  el.showPopover();
  anchor.setAttribute('aria-expanded', 'true');
  place(anchor);
  part.input.focus();
  if (!stock) {
    el.classList.add('waiting');
    part.wait.textContent = t('chooser.reading');
    part.count.textContent = '';
    part.clear.hidden = true;
    await read();
    if (!isOpenFor(anchor)) return;
    if (trouble) { part.wait.textContent = t('chooser.trouble', { why: told(trouble) }); return; }
    el.classList.remove('waiting');
  }
  open.f = preset(options, part.input.value.trim());
  // What was typed is looked for on the side only: a nation would hide most of the answers.
  if (open.f.q) Object.assign(open.f, { nation: null, division: null });
  filter({}, options.value);
}
