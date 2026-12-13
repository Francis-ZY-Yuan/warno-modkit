// The left column: the places by name, the beats in time order, and the map's layers.
import { h, button, refresh } from './dom.js';
import { state, update, select } from './store.js';
import { pointer } from './patch.js';
import { leftOpen, toggleLeft } from './layout.js';
import { beatsInOrder, clock } from './doc.js';
import { placeList } from './places.js';

export function drawLeft(el) {
  const { doc, sel, layers } = state;
  const entry = (name, small, on, target, key, ptr) =>
    button([name, h('small', {}, small)], () => select(target), on ? 'beat on' : 'beat', { 'data-key': key, 'data-ptr': ptr });
  const open = leftOpen();
  const fold = button(open ? '«' : '»', toggleLeft, 'bare fold', { 'data-key': 'fold-left', 'aria-expanded': String(open),
    'aria-label': `${open ? 'Hide' : 'Show'} places and layers`, title: `${open ? 'Hide' : 'Show'} places and layers` });
  if (!open) { refresh(el, fold, h('span', { class: 'side' }, 'Places and layers')); return; }
  refresh(el, fold, placeList(),
    doc.implementation?.kind !== 'code' && [h('h5', {}, 'Mission and beats'),
    entry('Mission', `${doc.flow.recipe} recipe`, sel?.type === 'flow', { type: 'flow' }, 'mission', '/flow'),
    beatsInOrder(doc).map(b => entry(b.label || b.id, `${b.kind} at ${clock(b.at_s)}`,
      sel?.type === 'beat' && sel.id === b.id, { type: 'beat', id: b.id }, `beat-${b.id}`, pointer('flow', 'beats', doc.flow.beats.indexOf(b))))],
    h('h5', {}, 'Layers'),
    Object.entries(layers).map(([name, on]) => h('label', { class: 'layer' },
      h('input', { type: 'checkbox', checked: on, 'data-key': `layer-${name}`,
        onchange: e => update({ layers: { ...state.layers, [name]: e.target.checked } }) }), name)));
}
