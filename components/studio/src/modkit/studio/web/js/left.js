// The left column: the beats in time order, and the map's layers.
import { h, button, refresh } from './dom.js';
import { state, update, select } from './store.js';
import { beatsInOrder, clock } from './doc.js';

export function drawLeft(el) {
  const { doc, sel, layers } = state;
  const entry = (name, small, on, target, key) =>
    button([name, h('small', {}, small)], () => select(target), on ? 'beat on' : 'beat', { 'data-key': key });
  refresh(el,
    h('h5', {}, 'Phases and beats'),
    entry('Mission', `recipe: ${doc.flow.recipe}`, sel?.type === 'flow', { type: 'flow' }, 'mission'),
    beatsInOrder(doc).map(b => entry(b.label || b.id, `${clock(b.at_s)} · ${b.kind}`,
      sel?.type === 'beat' && sel.id === b.id, { type: 'beat', id: b.id }, `beat-${b.id}`)),
    h('h5', {}, 'Layers'),
    Object.entries(layers).map(([name, on]) => h('label', { class: 'layer' },
      h('input', { type: 'checkbox', checked: on, 'data-key': `layer-${name}`,
        onchange: e => update({ layers: { ...state.layers, [name]: e.target.checked } }) }), name)));
}
