// Deck and forces: one table for each side's units on the map, one for the player's deck, then the arrivals, and the
// order of battle the design was written with (oob.js); after a build, also what the mod itself holds (built.js).
import { h, button, choice, field, refresh } from './dom.js';
import { state, edit, select } from './store.js';
import { SIDES, pointIds } from './doc.js';
import { put, pointer } from './patch.js';
import { unitField } from './combo.js';
import { about, card, nameOf, unitOf } from './units.js';
import { movers } from './editors.js';
import { drawArrivals } from './arrivals.js';
import { drawOob, hasOob } from './oob.js';
import { drawBuilt, hasBuilt } from './built.js';
import { t } from './i18n.js';

const TABLES = () => [
  { list: 'forces/player', title: t('forces.player'), where: t('forces.player.where'), spawn: true, none: t('forces.player.none') },
  { list: 'forces/enemy', title: t('forces.enemy'), where: t('forces.enemy.where'), spawn: true, none: t('forces.enemy.none') },
  { list: 'deck', title: t('forces.deck'), where: t('forces.deck.where'), none: t('forces.deck.none') },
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
    const set = what => v => edit(t('edit.value', { what: where, value: t(`edit.row.${what}`, { unit: r.unit, value: v ?? t('none.short') }) }), ifThere(now => [put(now, what, v, ...path, i)]));
    const number = (what, min, max) => h('td', { class: 'num' }, field(key(what), String(r[what] ?? 0), v => set(what)(Number(v)),
      { type: 'number', required: true, min, max, step: 1, 'aria-label': t(`${what}.of`, { name }) }));
    const on = state.sel?.type === 'row' && state.sel.list === list && state.sel.index === i;
    return h('tr', { class: on && 'on', 'data-ptr': pointer(...path, i) },
      h('td', { class: 'unit' }, h('div', {}, card(unit), h('div', { class: 'who' },
        unitField(key('unit'), r.unit, v => (v ? set('unit')(v) : false), { side, 'aria-label': t('unit') }), about(r.unit, unit, side)))),
      number('count', 1),
      h('td', { class: 'transport' }, spawn && !r.transport ? h('span', { class: 'dim', title: t('forces.ownRow.help') }, t('forces.ownRow')) : unitField(key('transport'), r.transport ?? '', v => set('transport')(v || null), { side, carries: r.unit, placeholder: t('none.lower'), 'aria-label': t('transport.of', { name }) }),
        r.transport && about(r.transport, unitOf(r.transport), side)),
      number('xp', 0, 3),
      !spawn && h('td', { class: 'deckpage' }, field(key('page'), r.page ?? '', set('page'), { placeholder: t('forces.page.usual'), 'aria-label': t('forces.page.of', { name }) })),
      spawn && h('td', { class: 'spawn' }, choice(key('spawn'), r.spawn, spawns, set('spawn'), { 'aria-label': t('forces.spawn.of', { name }) })),
      h('td', { class: 'act' }, movers(path, i, rows, t('what.in', { name: r.unit, where })), button('✕', () => {
        select(null);
        edit(t('remove.from', { name: r.unit, where }), ifThere(() => [{ op: 'remove', path: pointer(...path, i) }]));
      }, 'bare', { 'aria-label': t('remove.named', { name }), title: t('remove') })));
  }

  const add = unit => {
    if (!unit) return false;
    const value = { unit, count: 1, transport: null, xp: 0, ...(spawn && { spawn: spawns[0] }) };
    edit(t('add.to', { name: unit, where }), () => [{ op: 'add', path: pointer(...path, '-'), value }]);
    return true;
  };
  return [h('h3', {}, title),
    rows.length
      ? h('table', { class: 'units' }, h('tr', {}, [t('unit'), t('count'), t('transport'), t('xp'), spawn ? t('spawn') : t('deckPage'), ''].map(t => h('th', {}, t))), rows.map(unitRow))
      : h('p', { class: 'dim' }, none),
    h('div', { class: 'add' }, spawn && !spawns.length
      ? h('p', { class: 'dim' }, t('forces.needsPoint'))
      : unitField(`${list}-add`, '', add, { side, placeholder: t('unit.add'), 'aria-label': t('unit.addTo', { where }) }))];
}

let last = null;   // the selection already scrolled to
export function drawForces(el) {
  const { doc } = state;
  const code = doc.implementation?.kind === 'code';
  const empty = !doc.deck.length && !doc.arrivals?.length && SIDES.every(side => !doc.forces[side].length);
  // A recipe is built from the tables; code makes its own units, and the design's order of battle says which.
  const tables = !(code && empty) && [TABLES().map(table), drawArrivals(doc)];
  const made = hasBuilt() && drawBuilt(code ? null : 'next');
  const plan = ((code && !made) || hasOob(doc)) && [h('h2', { class: (tables || made) && 'next' }, t('forces.oob')),
    h('p', { class: 'dim' }, code ? t('forces.oob.code')
      : t('forces.oob.recipe')), drawOob(doc)];
  refresh(el, code && made, tables && h('h2', { class: code && made && 'next' }, t('step.forces')), tables, !code && made, plan);
  if (state.sel !== last) el.querySelector('tr.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
