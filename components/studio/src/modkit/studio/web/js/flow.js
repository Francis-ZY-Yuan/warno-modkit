// The flow strip of a recipe: its beats on a time axis, stacked into lanes where their labels would overlap. Dragging one
// along the axis moves it in time. An Operation written as code has no beats, and the checks take the strip.
import { h, button, refresh } from './dom.js';
import { state, select, update } from './store.js';
import { pointer } from './patch.js';
import { beatsInOrder, clock, same } from './doc.js';
import { moveBeat, titleOf } from './beats.js';

const STEPS = [60, 120, 300, 600, 900, 1800, 3600];

const SNAP = 5;   // seconds

// Drag a beat along the axis, on which a second is `px` wide. The strip is not drawn again while the button is down.
function movable(el, b, px) {
  el.addEventListener('pointerdown', e => {
    if (e.button !== 0 || state.commenting) return;
    const left = parseFloat(el.style.left);
    let to = null;
    const move = now => {
      const by = now.clientX - e.clientX;
      if (to === null && Math.abs(by) < 4) return;
      to = Math.max(0, Math.round((b.at_s + by / px) / SNAP) * SNAP);
      el.style.left = `${left + (to - b.at_s) * px}px`;
      el.textContent = `${titleOf(b)}, ${clock(to)}`;
      el.classList.add('moving');
    };
    const end = now => {
      for (const [type, f] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) el.removeEventListener(type, f);
      if (to === null) return;
      el.addEventListener('click', stop => stop.stopImmediatePropagation(), { capture: true, once: true });
      if (now.type === 'pointerup' && to !== b.at_s) moveBeat(b, to);
      else update();
    };
    el.setPointerCapture(e.pointerId);
    for (const [type, f] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) el.addEventListener(type, f);
  });
  return el;
}

export function drawFlow(el) {
  el.hidden = state.doc.implementation?.kind === 'code';
  if (el.hidden) return;
  const now = beatsInOrder(state.doc);
  const proposed = state.preview ? state.preview.doc.flow.beats.filter(b => !now.some(n => same(n, b))) : [];
  const beats = [...now.map(b => ({ b, ghost: false })), ...proposed.map(b => ({ b, ghost: true }))]
    .sort((x, y) => (x.b.at_s ?? 0) - (y.b.at_s ?? 0));
  const width = Math.max(300, el.clientWidth - 24);
  const least = document.body.classList.contains('stack') ? 50 : 92;
  const end = Math.max(300, ...beats.map(x => x.b.at_s ?? 0)) * 1.12;
  const step = STEPS.find(t => end / t <= 12) ?? Math.ceil(end / 12 / 3600) * 3600;
  const ticks = [];
  for (let t = 0; t < end; t += step) ticks.push(h('span', { class: 'tick', style: `left:${t / end * width}px` }, clock(t)));

  const lanes = [];   // where each lane is free from, in px
  const marks = beats.map(({ b, ghost }) => {
    const text = `${b.label || b.id}${ghost ? ' (proposed)' : ''}`;
    const room = text.length * 7.5 + 20;
    const left = Math.max(0, Math.min((b.at_s ?? 0) / end * width, width - room));
    let lane = lanes.findIndex(free => free <= left);
    if (lane < 0) lane = lanes.length;
    lanes[lane] = left + room;
    const on = !ghost && state.sel?.type === 'beat' && state.sel.id === b.id;
    const cls = ghost ? 'ghost' : `${b.kind === 'wave' ? 'wave' : ''}${on ? ' on' : ''}`;
    const chip = button(text, () => { if (!ghost) select({ type: 'beat', id: b.id }); }, cls,
      { style: `left:${left}px;top:${20 + lane * 24}px`, title: ghost ? `At ${clock(b.at_s)}` : `At ${clock(b.at_s)}. Drag it to move it in time.`, 'data-key': `flow-${ghost}-${b.id}`,
        'data-ptr': !ghost && pointer('flow', 'beats', state.doc.flow.beats.indexOf(b)) });
    return ghost ? chip : movable(chip, b, width / end);
  });
  refresh(el, h('h5', {}, 'Flow (minutes:seconds)'),
    h('div', { class: 'track', style: `width:${width}px;height:${Math.max(least, 26 + lanes.length * 24)}px` }, ticks, marks,
      !beats.length && h('p', {}, 'No waves or messages yet. Add one under Implementation.')));
}
