// Arrivals: where units bought after the launch come in. Each is a line from its start to its end, as the page's table,
// as the inspector's panel, and as two handles on the map (shapes.js, map.js).
import { h, button, choice, field, row, toast } from './dom.js';
import { edit, select, state } from './store.js';
import { pointer, put } from './patch.js';
import { movers, nextId, remove, still } from './editors.js';
import { boxOf, wholeArea } from './boxes.js';

const KINDS = [['land', 'By land'], ['air', 'By air']];
const ENDS = [['start', 'From'], ['end', 'To']];
export const arrivalsOf = doc => doc.arrivals ?? [];
export const arrivalOf = (doc, id) => arrivalsOf(doc).find(a => a.id === id);

export function setArrival(a, key, value, what) {
  edit(`${what} arrival ${a.id}`, doc => {
    const i = arrivalsOf(doc).findIndex(x => x.id === a.id);
    return i < 0 ? null : [put(doc.arrivals[i], key, value, 'arrivals', i)];
  });
}

// A new one ends in the middle of the player's deployment zone, where it must, and starts at the nearest edge.
function made(doc, kind) {
  const area = doc.map.cut ?? wholeArea();
  const zone = doc.zones.find(z => z.kind === 'deploy' && z.side === 'player');
  const [x0, y0, x1, y1] = zone ? boxOf(zone.ring) : area;
  const beside = Math.min(12 * arrivalsOf(doc).length, (y1 - y0) / 4);   // not on top of the one before
  const end = [Math.round((x0 + x1) / 2), Math.round((y0 + y1) / 2 + beside)];
  const edges = [[Math.ceil(area[0]), end[1]], [Math.floor(area[2]), end[1]], [end[0], Math.ceil(area[1])], [end[0], Math.floor(area[3])]];
  const far = p => Math.hypot(p[0] - end[0], p[1] - end[1]);
  return { id: nextId(arrivalsOf(doc), `${kind.toUpperCase()}_`), kind, start: edges.reduce((a, b) => (far(b) < far(a) ? b : a)), end };
}

const place = (a, end, says) => h('span', { class: 'pair' }, ['x', 'y'].map((axis, n) => field(`arrival-${a.id}-${end}-${axis}`, String(a[end][n]),
  v => { setArrival(a, end, a[end].with(n, Number(v)), `Move the ${end} of`); return true; }, { type: 'number', required: true, min: 0, step: 'any', 'aria-label': `${says} ${axis}, arrival ${a.id}` })));

function name(a, i) {
  return field(`arrival-${i}-id`, a.id, typed => {
    const id = typed.trim();
    if (!id || (id !== a.id && arrivalOf(state.doc, id))) { if (id) toast(`There is an arrival ${id} already.`); return false; }
    setArrival(a, 'id', id, `Rename to ${id} the`);
    if (state.sel?.type === 'arrival' && state.sel.id === a.id) select({ type: 'arrival', id });
    return true;
  }, { spellcheck: 'false', required: true, pattern: '[A-Za-z][A-Za-z0-9_]*', title: 'Letters, digits and _, a letter first', 'aria-label': 'Name of the arrival' });
}
const kind = a => choice(`arrival-${a.id}-kind`, a.kind, KINDS, v => setArrival(a, 'kind', v, `${v === 'air' ? 'By air' : 'By land'}:`), { 'aria-label': `Kind of arrival ${a.id}` });

export function removeArrival(a) {
  const i = arrivalsOf(state.doc).findIndex(x => x.id === a.id);
  select(null);
  edit(`Remove arrival ${a.id}`, doc => (still(doc, ['arrivals', i], a) ? [{ op: 'remove', path: pointer('arrivals', i) }] : null));
}

export const arrivalPanel = a => [h('h5', {}, 'Arrival'), row('Name', name(a, arrivalsOf(state.doc).indexOf(a))), row('Kind', kind(a)),
  ENDS.map(([end, says]) => row(says, place(a, end, says))),
  h('p', { class: 'dim' }, 'Drag its two ends on the map. It must end in a deployment zone of the player.'),
  h('div', { class: 'btns' }, button('Delete arrival', () => removeArrival(a)))];

export function drawArrivals(doc) {
  const rows = arrivalsOf(doc);
  const add = (k, text) => button(text, () => { const a = made(state.doc, k); edit(`Add arrival ${a.id}`, () => [{ op: 'add', path: '/arrivals/-', value: a }]); select({ type: 'arrival', id: a.id }); },
    '', { 'data-key': `arrival-add-${k}` });
  return [h('h3', {}, 'Arrivals'),
    h('p', { class: 'dim' }, rows.length ? 'Where units bought after the launch come in. Each ends in a deployment zone of the player.'
      : doc.deck.length ? 'None of its own, so bought units come in where the map itself lets them. Add both kinds to choose the places yourself.'
        : 'Where units bought after the launch come in. There is no deck to buy from yet.'),
    rows.length > 0 && h('table', { class: 'arrivals' }, h('tr', {}, ['Name', 'Kind', 'From (x, y)', 'To (x, y)', ''].map(t => h('th', {}, t))), rows.map((a, i) =>
      h('tr', { class: state.sel?.type === 'arrival' && state.sel.id === a.id && 'on', 'data-ptr': pointer('arrivals', i) },
        h('td', {}, name(a, i)), h('td', {}, kind(a)), ENDS.map(([end, says]) => h('td', {}, place(a, end, says))),
        h('td', { class: 'act' }, button('On the map', () => select({ type: 'arrival', id: a.id }, 'map'), 'bare', { 'data-key': `arrival-show-${i}` }),
          movers(['arrivals'], i, rows, `arrival ${a.id}`), remove(['arrivals', i], a, `arrival ${a.id}`))))),
    h('div', { class: 'btns' }, add('land', 'Add an arrival by land'), add('air', 'Add an arrival by air'))];
}
