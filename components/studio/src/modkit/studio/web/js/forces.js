// Deck and forces: one table for each side's units on the map, one for the player's deck.
import { h, button, choice, field, refresh } from './dom.js';
import { state, edit, select } from './store.js';
import { pointIds } from './doc.js';
import { put, pointer } from './patch.js';
import { unitField } from './combo.js';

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

  function unitRow(r, i) {
    const key = name => `${list}-${i}-${name}`;
    // The row is found by number, so make sure it is still the one that was on screen.
    const ifThere = make => doc => (rowsOf(doc, list)[i]?.unit === r.unit ? make(rowsOf(doc, list)[i]) : null);
    const set = name => v => edit(`${r.unit} in ${where}: ${name} ${v ?? 'none'}`, ifThere(now => [put(now, name, v, ...path, i)]));
    const number = (name, min) => h('td', { class: 'num' }, field(key(name), String(r[name] ?? 0), v => set(name)(Number(v)),
      { type: 'number', required: true, min, step: 1, 'aria-label': `${name} of ${r.unit}` }));
    const on = state.sel?.type === 'row' && state.sel.list === list && state.sel.index === i;
    return h('tr', { class: on && 'on', 'data-ptr': pointer(...path, i) },
      h('td', {}, unitField(key('unit'), r.unit, v => (v ? set('unit')(v) : false), { 'aria-label': 'Unit' })),
      number('count', 1),
      h('td', {}, unitField(key('transport'), r.transport ?? '', v => set('transport')(v || null), { placeholder: 'none', 'aria-label': `Transport of ${r.unit}` })),
      number('xp', 0),
      !spawn && h('td', { class: 'deckpage' }, field(key('page'), r.page ?? '', set('page'), { placeholder: 'Battlegroup', 'aria-label': `Deck page of ${r.unit}` })),
      spawn && h('td', { class: 'spawn' }, choice(key('spawn'), r.spawn, spawns, set('spawn'), { 'aria-label': `Spawn of ${r.unit}` })),
      h('td', { class: 'act' }, button('✕', () => {
        select(null);
        edit(`Remove ${r.unit} from ${where}`, ifThere(() => [{ op: 'remove', path: pointer(...path, i) }]));
      }, 'bare', { 'aria-label': `Remove ${r.unit}` })));
  }

  const add = unit => {
    if (!unit) return false;
    const value = { unit, count: 1, transport: null, xp: 0, ...(spawn && { spawn: spawns[0] }) };
    edit(`Add ${unit} to ${where}`, () => [{ op: 'add', path: pointer(...path, '-'), value }]);
    return true;
  };
  return [h('h3', {}, title),
    rows.length
      ? h('table', {}, h('tr', {}, ['Unit', 'Count', 'Transport', 'XP', spawn ? 'Spawn' : 'Page', ''].map(t => h('th', {}, t))), rows.map(unitRow))
      : h('p', { class: 'dim' }, none),
    h('div', { class: 'add' }, spawn && !spawns.length
      ? h('p', { class: 'dim' }, 'Add a point on the map first: units need one to spawn at.')
      : unitField(`${list}-add`, '', add, { placeholder: 'Add a unit: type to search', 'aria-label': `Add a unit to ${where}` }))];
}

let last = null;   // the selection already scrolled to
export function drawForces(el) {
  refresh(el, TABLES.map(table));
  if (state.sel !== last) el.querySelector('tr.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
