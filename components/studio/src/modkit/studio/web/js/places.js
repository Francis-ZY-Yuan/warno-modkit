// Named places: the points of the map by name, the names in the design that have none yet, and the places an agent asks
// for. The modder answers with a click on the map, which adds a point with that name: an edit like any other.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, edit, select, fail } from './store.js';
import { placed } from './boxes.js';
import { look, nameOf } from './agent.js';
import { placeNext, placing } from './map.js';
import { t } from './i18n.js';

const key = name => name.replace(/[\W_]+/g, ' ').trim().toLowerCase().replace(/^the /, '');   // as places.py reads a name
const here = name => state.doc.points.find(p => [p.label, p.id].some(x => x && key(x) === key(name)));
const asked = () => (state.places?.questions ?? []).filter(q => q.status === 'open' && !here(q.name));
const unplaced = () => (state.places?.unplaced ?? []).filter(name => !here(name));

// The place was clicked: the question is answered by the point itself.
export function placeAt(name, at) {
  const taken = new Set([...state.doc.points, ...state.doc.zones].map(x => x.id));
  const stem = name.toUpperCase().normalize('NFKD').replace(/[^A-Z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'PLACE';
  let id = stem;
  for (let n = 2; taken.has(id); n += 1) id = `${stem}_${n}`;
  edit(t('edit.place', { name }), () => [{ op: 'add', path: '/points/-', value: { id, at, label: name } }]);
  const next = asked().find(q => key(q.name) !== key(name));
  if (next) placeNext(next.name); else select({ type: 'point', id });
}

async function notHere(name) {
  try { update({ places: await api.notHere(state.opId, name) }); look(); } catch (error) { fail(error); }
}

const show = name => () => { update({ tab: 'map', sel: null, layers: { ...state.layers, Points: true } }); placeNext(placing() === name ? null : name); };
const acts = (name, main) => h('div', { class: 'btns' },
  button(placing() === name ? t('places.click') : t('places.show'), show(name), placing() === name ? 'on' : main, { 'data-key': `place-${key(name)}` }),
  button(t('places.notHere'), () => notHere(name), '', { 'data-key': `nowhere-${key(name)}` }));

// The agent's questions, in the right panel on every step.
export function drawQuestions(el) {
  const open = asked();
  el.hidden = !open.length;
  refresh(el, open.length > 0 && h('h5', {}, t('places.asks'), h('span', { class: 'count' }, String(open.length))),
    open.map(q => h('div', { class: 'prop', 'data-key': `question-${q.id}` }, h('b', {}, t('places.where', { name: q.name })),
      q.why && h('div', {}, q.why), h('div', { class: 'dim' }, nameOf(q.author)), acts(q.name, 'go'))));
}

// The list in the map's left column.
export function placeList() {
  const { doc, sel } = state;
  const wanted = [...new Set([...asked().map(q => q.name), ...unplaced()])];
  return [h('h5', {}, t('places'), wanted.length > 0 && h('span', { class: 'count', title: t('places.lost') }, String(wanted.length))),
    wanted.map(name => h('div', { class: 'lost' }, h('b', {}, name), h('small', {}, asked().some(q => q.name === name) ? t('places.askedFor') : t('places.named')), acts(name))),
    doc.points.map((p, i) => button([p.label || p.id, h('small', {}, placed(p.at))],
      () => select({ type: 'point', id: p.id }), sel?.type === 'point' && sel.id === p.id ? 'beat on' : 'beat', { 'data-key': `place-at-${p.id}`, 'data-ptr': `/points/${i}` })),
    h('form', { class: 'add', onsubmit: e => {
      e.preventDefault();
      const name = e.target.elements.place.value.trim();
      if (!name) return;
      e.target.elements.place.value = '';
      const there = here(name);
      if (there) select({ type: 'point', id: there.id }); else show(name)();
    } }, h('input', { name: 'place', 'data-key': 'place-name', placeholder: t('places.add'), 'aria-label': t('places.add.label'), maxlength: 60, autocomplete: 'off' }))];
}
