// Deck and forces: one table for each side's units on the map, one for the player's deck.
import { h, button, choice, field, refresh } from './dom.js';
import { state, edit, select } from './store.js';
import { SIDES, pointIds } from './doc.js';
import { put, pointer } from './patch.js';
import { unitField } from './combo.js';
import { about, card, nameOf, unitOf } from './units.js';

const TABLES = [
  { list: 'forces/player', title: 'Player forces', where: "the player's forces", spawn: true, none: 'The player starts with no units on the map. Add one below, or give the player a deck.' },
  { list: 'forces/enemy', title: 'Enemy forces', where: "the enemy's forces", spawn: true, none: 'No enemy stands on the map at the start. Add a unit below, or let waves bring them in.' },
  { list: 'deck', title: 'Player deck', where: 'the deck', none: 'No cards, so the Operation starts without a deployment phase. Add one below to give the player a deck.' },
];

const rowsOf = (doc, list) => list.split('/').reduce((node, key) => node[key], doc);

function table({ list, title, where, spawn, none }) {
  const path = list.split('/');
  const rows = rowsOf(state.doc, list);
  const spawns = pointIds(state.doc);
  const side = list === 'forces/enemy' ? 'enemy' : 'player';

  function unitRow(r, i) {
    const key = name => `${list}-${i}-${name}`;
    const unit = unitOf(r.unit);
    const name = nameOf(r.unit);
    // The row is found by number, so make sure it is still the one that was on screen.
    const ifThere = make => doc => (rowsOf(doc, list)[i]?.unit === r.unit ? make(rowsOf(doc, list)[i]) : null);
    const set = what => v => edit(`${r.unit} in ${where}: ${what} ${v ?? 'none'}`, ifThere(now => [put(now, what, v, ...path, i)]));
    const number = (what, min) => h('td', { class: 'num' }, field(key(what), String(r[what] ?? 0), v => set(what)(Number(v)),
      { type: 'number', required: true, min, step: 1, 'aria-label': `${what} of ${name}` }));
    const on = state.sel?.type === 'row' && state.sel.list === list && state.sel.index === i;
    return h('tr', { class: on && 'on', 'data-ptr': pointer(...path, i) },
      h('td', { class: 'unit' }, h('div', {}, card(unit), h('div', { class: 'who' },
        unitField(key('unit'), r.unit, v => (v ? set('unit')(v) : false), { side, 'aria-label': 'Unit' }), about(r.unit, unit, side)))),
      number('count', 1),
      h('td', { class: 'transport' }, unitField(key('transport'), r.transport ?? '', v => set('transport')(v || null), { side, placeholder: 'none', 'aria-label': `Transport of ${name}` }),
        r.transport && about(r.transport, unitOf(r.transport), side)),
      number('xp', 0),
      !spawn && h('td', { class: 'deckpage' }, field(key('page'), r.page ?? '', set('page'), { placeholder: 'Battlegroup', 'aria-label': `Deck page of ${name}` })),
      spawn && h('td', { class: 'spawn' }, choice(key('spawn'), r.spawn, spawns, set('spawn'), { 'aria-label': `Spawn of ${name}` })),
      h('td', { class: 'act' }, button('✕', () => {
        select(null);
        edit(`Remove ${r.unit} from ${where}`, ifThere(() => [{ op: 'remove', path: pointer(...path, i) }]));
      }, 'bare', { 'aria-label': `Remove ${name}` })));
  }

  const add = unit => {
    if (!unit) return false;
    const value = { unit, count: 1, transport: null, xp: 0, ...(spawn && { spawn: spawns[0] }) };
    edit(`Add ${unit} to ${where}`, () => [{ op: 'add', path: pointer(...path, '-'), value }]);
    return true;
  };
  return [h('h3', {}, title),
    rows.length
      ? h('table', { class: 'units' }, h('tr', {}, ['Unit', 'Count', 'Transport', 'XP', spawn ? 'Spawn' : 'Page', ''].map(t => h('th', {}, t))), rows.map(unitRow))
      : h('p', { class: 'dim' }, none),
    h('div', { class: 'add' }, spawn && !spawns.length
      ? h('p', { class: 'dim' }, 'Add a point on the map first: units need one to spawn at.')
      : unitField(`${list}-add`, '', add, { side, placeholder: 'Add a unit: type its name', 'aria-label': `Add a unit to ${where}` }))];
}

// The order of battle the design was written with. It is what the authoring page shows; the tables above are what the
// recipe builds from.
const sideOf = (doc, style) => (doc.page.sides?.enemy === style ? 'enemy' : 'player');
const oob = doc => (doc.page?.sections ?? []).flatMap((s, i) => (s.oob ?? []).map((force, k) => ({ force, path: ['page', 'sections', i, 'oob', k] })));
const planned = doc => oob(doc).map(({ force, path }) => h('section', { class: 'oob', 'data-ptr': pointer(...path) }, h('h3', {}, force.title),
  (force.groups ?? []).map(g => [h('h5', {}, g.name, g.when && h('span', { class: 'at' }, g.when)), g.note && h('p', { class: 'dim' }, g.note),
    h('ul', { class: 'cards' }, (g.units ?? []).map(([count, label, ids]) => {
      const list = String(ids ?? '').split(' · ').filter(Boolean);
      return h('li', {}, card(unitOf(list[0])), h('div', { class: 'who' }, h('b', {}, `${count} × ${label}`),
        list.map(id => about(id, unitOf(id), sideOf(doc, force.style)))));
    }))])));

let last = null;   // the selection already scrolled to
export function drawForces(el) {
  const { doc } = state;
  const plan = planned(doc);
  const tables = TABLES.map(table);
  const empty = !doc.deck.length && SIDES.every(side => !doc.forces[side].length);
  refresh(el, h('h2', {}, 'Forces and deck'), plan.length && empty && doc.implementation?.kind === 'code'
    ? [h('p', { class: 'dim' }, 'The order of battle of the design. The code makes these units; ask your agent to change them.'), plan]
    : [tables, plan.length > 0 && [h('h2', { class: 'next' }, 'Order of battle of the design'), plan]]);
  if (state.sel !== last) el.querySelector('tr.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
