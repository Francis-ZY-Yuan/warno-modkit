// Arrivals: where units bought after the launch come in. Each is a line from its start to its end, as the page's table,
// as the inspector's panel, and as two handles on the map (shapes.js, map.js).
import { h, button, choice, field, row, toast } from './dom.js';
import { edit, select, state } from './store.js';
import { pointer, put } from './patch.js';
import { movers, nextId, remove, still } from './editors.js';
import { boxOf, wholeArea } from './boxes.js';
import { t } from './i18n.js';

const KINDS = () => [['land', t('arrival.land')], ['air', t('arrival.air')]];
const ENDS = () => [['start', t('arrival.start')], ['end', t('arrival.end')]];
export const arrivalsOf = doc => doc.arrivals ?? [];
export const arrivalOf = (doc, id) => arrivalsOf(doc).find(a => a.id === id);

export function setArrival(a, key, value, message) {
  edit(message, doc => {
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
  v => { setArrival(a, end, a[end].with(n, Number(v)), t(`edit.arrival.${end}`, { id: a.id })); return true; }, { type: 'number', required: true, min: 0, step: 'any', 'aria-label': t('arrival.axis', { end: says, axis, id: a.id }) })));

function name(a, i) {
  return field(`arrival-${i}-id`, a.id, typed => {
    const id = typed.trim();
    if (!id || (id !== a.id && arrivalOf(state.doc, id))) { if (id) toast(t('arrival.taken', { id })); return false; }
    setArrival(a, 'id', id, t('edit.arrival.name', { from: a.id, to: id }));
    if (state.sel?.type === 'arrival' && state.sel.id === a.id) select({ type: 'arrival', id });
    return true;
  }, { spellcheck: 'false', required: true, pattern: '[A-Za-z][A-Za-z0-9_]*', title: t('idRule'), 'aria-label': t('arrival.name') });
}
const kind = a => choice(`arrival-${a.id}-kind`, a.kind, KINDS(), v => setArrival(a, 'kind', v, v === 'air' ? t('edit.arrival.air', { id: a.id }) : t('edit.arrival.land', { id: a.id })), { 'aria-label': t('arrival.kind', { id: a.id }) });

export function removeArrival(a) {
  const i = arrivalsOf(state.doc).findIndex(x => x.id === a.id);
  select(null);
  edit(t('edit.arrival.remove', { id: a.id }), doc => (still(doc, ['arrivals', i], a) ? [{ op: 'remove', path: pointer('arrivals', i) }] : null));
}

export const arrivalPanel = a => [h('h5', {}, t('arrival')), row(t('name'), name(a, arrivalsOf(state.doc).indexOf(a))), row(t('kind'), kind(a)),
  ENDS().map(([end, says]) => row(says, place(a, end, says))),
  h('p', { class: 'dim' }, t('arrival.help')),
  h('div', { class: 'btns' }, button(t('arrival.delete'), () => removeArrival(a)))];

export function drawArrivals(doc) {
  const rows = arrivalsOf(doc);
  const add = (k, text) => button(text, () => { const a = made(state.doc, k); edit(t('edit.arrival.add', { id: a.id }), () => [{ op: 'add', path: '/arrivals/-', value: a }]); select({ type: 'arrival', id: a.id }); },
    '', { 'data-key': `arrival-add-${k}` });
  return [h('h3', {}, t('arrivals')),
    h('p', { class: 'dim' }, rows.length ? t('arrivals.says')
      : doc.deck.length ? t('arrivals.none')
        : t('arrivals.noDeck')),
    rows.length > 0 && h('table', { class: 'arrivals' }, h('tr', {}, [t('name'), t('kind'), t('arrivals.from'), t('arrivals.to'), ''].map(t => h('th', {}, t))), rows.map((a, i) =>
      h('tr', { class: state.sel?.type === 'arrival' && state.sel.id === a.id && 'on', 'data-ptr': pointer('arrivals', i) },
        h('td', {}, name(a, i)), h('td', {}, kind(a)), ENDS().map(([end, says]) => h('td', {}, place(a, end, says))),
        h('td', { class: 'act' }, button(t('onMap'), () => select({ type: 'arrival', id: a.id }, 'map'), 'bare', { 'data-key': `arrival-show-${i}` }),
          movers(['arrivals'], i, rows, t('what.arrival', { id: a.id })), remove(['arrivals', i], a, t('what.arrival', { id: a.id })))))),
    h('div', { class: 'btns' }, add('land', t('arrivals.addLand')), add('air', t('arrivals.addAir')))];
}
