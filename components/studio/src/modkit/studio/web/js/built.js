// What the last good build holds, read from the mod's own files by the studio (modkit.ops.operation.built): shown, never edited.
import { h } from './dom.js';
import { state } from './store.js';
import { about, card, unitOf, nameOf } from './units.js';
import { SIDES } from './doc.js';
import { t } from './i18n.js';


const rows = (units, side) => h('table', { class: 'units' }, h('tr', {}, [t('unit'), t('count')].map(t => h('th', {}, t))),
  units.map(u => h('tr', {}, h('td', { class: 'unit' }, h('div', {}, card(unitOf(u.unit)), h('div', { class: 'who' }, h('b', {}, nameOf(u.unit)),
    u.transport && h('small', {}, t('built.in', { transport: nameOf(u.transport) })), about(u.unit, unitOf(u.unit), side)))), h('td', { class: 'num' }, String(u.count)))));
const group = (name, when, units, side) => h('section', { class: 'group' }, h('div', { class: 'grouphead' }, h('b', { class: 'name' }, name), h('span', { class: 'dim' }, when)), rows(units, side));

export const hasBuilt = () => Boolean(state.loop?.forces);

export function drawBuilt(after) {
  const found = state.loop.forces;
  return [h('h2', { class: after }, t('built.title')),
    h('p', { class: found.current ? 'dim' : 'caution' }, t('built.from', { n: found.n }), ' ', found.current ? t('built.current') : t('built.old')),
    SIDES.map(side => {
      const { decks, groups } = found[side];
      const stock = decks.filter(d => !d.own).map(d => d.name);
      return h('section', { class: 'oob', 'data-built': side }, h('div', { class: 'grouphead force' }, h('b', { class: 'name' }, t(`side.${side}`))),
        decks.filter(d => d.cards.length).map(d => group(t('deck'), t('built.call'), d.cards, side)),
        stock.length > 0 && h('p', { class: 'dim' }, t('built.stock', { decks: stock.join(', ') })),
        groups.map(g => group(g.name, g.when, g.units, side)),
        !decks.length && !groups.length && h('p', { class: 'dim' }, t('built.none')));
    })];
}
