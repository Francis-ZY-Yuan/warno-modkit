// What the last good build holds, read from the mod's own files by the studio (built.py): shown, never edited.
import { h } from './dom.js';
import { state } from './store.js';
import { about, card, unitOf, nameOf } from './units.js';
import { SIDES } from './doc.js';

const TITLES = { player: 'Player', enemy: 'Enemy' };
const rows = (units, side) => h('table', { class: 'units' }, h('tr', {}, ['Unit', 'Count'].map(t => h('th', {}, t))),
  units.map(u => h('tr', {}, h('td', { class: 'unit' }, h('div', {}, card(unitOf(u.unit)), h('div', { class: 'who' }, h('b', {}, nameOf(u.unit)),
    u.transport && h('small', {}, `in ${nameOf(u.transport)}`), about(u.unit, unitOf(u.unit), side)))), h('td', { class: 'num' }, String(u.count)))));
const group = (name, when, units, side) => h('section', { class: 'group' }, h('div', { class: 'grouphead' }, h('b', { class: 'name' }, name), h('span', { class: 'dim' }, when)), rows(units, side));

export const hasBuilt = () => Boolean(state.loop?.forces);

export function drawBuilt(after) {
  const found = state.loop.forces;
  return [h('h2', { class: after }, 'In the built mod'),
    h('p', { class: found.current ? 'dim' : 'caution' }, `Read from build ${found.n}. `, found.current ? 'These are the units the mod has.' : 'The Operation has changed since: build again to bring this up to date.'),
    SIDES.map(side => {
      const { decks, groups } = found[side];
      const stock = decks.filter(d => !d.own).map(d => d.name);
      return h('section', { class: 'oob', 'data-built': side }, h('div', { class: 'grouphead force' }, h('b', { class: 'name' }, TITLES[side])),
        decks.filter(d => d.cards.length).map(d => group('Deck', 'to call in', d.cards, side)),
        stock.length > 0 && h('p', { class: 'dim' }, `Uses the game's own deck: ${stock.join(', ')}`),
        groups.map(g => group(g.name, g.when, g.units, side)),
        !decks.length && !groups.length && h('p', { class: 'dim' }, 'No units'));
    })];
}
