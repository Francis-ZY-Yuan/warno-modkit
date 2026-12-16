// The left column: the places by name, the beats in time order, and the map's layers.
import { h, button, refresh } from './dom.js';
import { state, update, select } from './store.js';
import { pointer } from './patch.js';
import { leftOpen, toggleLeft } from './layout.js';
import { beatsInOrder, clock } from './doc.js';
import { placeList } from './places.js';
import { kindOf } from './beats.js';
import { t } from './i18n.js';

export function drawLeft(el) {
  const { doc, sel, layers } = state;
  const entry = (name, small, on, target, key, ptr) =>
    button([name, h('small', {}, small)], () => select(target), on ? 'beat on' : 'beat', { 'data-key': key, 'data-ptr': ptr });
  const open = leftOpen();
  const fold = button(open ? '«' : '»', toggleLeft, 'bare fold', { 'data-key': 'fold-left', 'aria-expanded': String(open),
    'aria-label': open ? t('left.hide') : t('left.show'), title: open ? t('left.hide') : t('left.show') });
  if (!open) { refresh(el, fold, h('span', { class: 'side' }, t('left.title'))); return; }
  refresh(el, fold, placeList(),
    doc.implementation?.kind !== 'code' && [h('h5', {}, t('left.beats')),
    entry(t('mission'), t('left.recipe', { recipe: doc.flow.recipe }), sel?.type === 'flow', { type: 'flow' }, 'mission', '/flow'),
    beatsInOrder(doc).map(b => entry(b.label || b.id, t('left.beat', { kind: kindOf(b), at: clock(b.at_s) }),
      sel?.type === 'beat' && sel.id === b.id, { type: 'beat', id: b.id }, `beat-${b.id}`, pointer('flow', 'beats', doc.flow.beats.indexOf(b))))],
    h('h5', {}, t('left.layers')),
    Object.entries(layers).map(([name, on]) => h('label', { class: 'layer' },
      h('input', { type: 'checkbox', checked: on, 'data-key': `layer-${name}`,
        onchange: e => update({ layers: { ...state.layers, [name]: e.target.checked } }) }), t(`layer.${name}`))));
}
