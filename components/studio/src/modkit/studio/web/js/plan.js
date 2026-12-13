// What stands beside the map for the plan: the phases to step through under it, the palette to place marks from, and
// the inspector's panel for one mark.
import { h, button, choice, field, refresh, row } from './dom.js';
import { state, update } from './store.js';
import { SIDES } from './doc.js';
import { symbolKinds, symbolUrl, unitOf, about, card } from './units.js';
import { unitField } from './combo.js';
import { DRAWN, KINDS, half, marksOf, nameOfMark, phaseNow, removeBend, removeMark, setMark, showsIn, sideOfStyle, stepPhase, stops, styleOfSide, stylesOf, tint } from './marks.js';

// A storyboard's prose without its marking: {style:words} and **bold**.
const plain = text => (text ?? '').replace(/\{[\w-]+:([^{}]*)\}/g, '$1').replaceAll('**', '');

// ---- the phases

export function drawPhases(el) {
  const phases = state.doc.phases ?? [];
  el.hidden = !phases.length;
  if (!phases.length) { refresh(el); return; }
  const now = phaseNow(state.doc);
  const at = phases.findIndex(p => p.id === now);
  const phase = phases[at];
  const count = marksOf(state.doc).filter(m => showsIn(m, now)).length;
  const chip = (id, text) => button(text, () => update({ phase: id }), id === now ? 'on' : '', { 'data-key': `phase-${id ?? 'all'}`, 'aria-pressed': String(id === now) });
  const was = el.querySelector('.chips')?.scrollLeft ?? 0;
  const shown = el.dataset.phase;
  refresh(el,
    h('div', { class: 'stepper' },
      button('‹', () => stepPhase(-1), '', { 'data-key': 'phase-back', 'aria-label': 'Phase before', disabled: now === null }),
      h('div', { class: 'chips' }, chip(null, 'All'), phases.map(p => chip(p.id, `${p.id} · ${p.name || 'No name'}`))),
      button('›', () => stepPhase(1), '', { 'data-key': 'phase-next', 'aria-label': 'Next phase', disabled: at === phases.length - 1 })),
    phase ? h('div', { class: 'now', 'data-ptr': `/phases/${at}` },
      h('b', {}, phase.name || phase.id), phase.time && h('span', { class: 'at' }, phase.time),
      h('span', { class: phase.ends_when ? '' : 'dim' }, phase.ends_when ? `Ends when: ${plain(phase.ends_when)}` : 'Ends when: not written yet'))
      : h('div', { class: 'now' }, h('b', {}, 'Every phase'), h('span', { class: 'dim' }, `${count} marks. Pick a phase to see only its own.`)));
  const chips = el.querySelector('.chips');
  chips.scrollLeft = was;
  if (shown !== String(now)) {
    el.dataset.phase = String(now);
    const on = chips.querySelector('.on');
    if (on.offsetLeft < chips.scrollLeft || on.offsetLeft + on.offsetWidth > chips.scrollLeft + chips.clientWidth) chips.scrollLeft = on.offsetLeft - 40;
  }
}

// ---- the palette

let style = null;   // the style the next mark is drawn in
let unit = '';      // the real unit last picked

const styleNow = () => (style in stylesOf(state.doc) ? style : styleOfSide(state.doc, 'player') ?? Object.keys(stylesOf(state.doc))[0]);
const styleChoices = doc => Object.keys(stylesOf(doc)).map(name => {
  const side = sideOfStyle(doc, name);
  return [name, side && side !== name ? `${name} (${side})` : name];
});

export const toolHint = ({ kind }) => (kind === 'ring' ? 'Drag from the middle of the circle to its edge. Esc cancels.'
  : DRAWN.includes(kind) ? 'Drag from where it starts to where it ends. Esc cancels.' : `Click the map to place the ${KINDS[kind].toLowerCase()}. Esc cancels.`);

// Draws the palette into `el`. `tool` is what the next gesture on the map makes, {kind, style, symbol?, unit?}; `take` sets
// it, or drops it with null.
export function drawPalette(el, open, tool, take) {
  const { doc } = state;
  // Drawn again only when something in it changed: a redraw of the map would shut the list of units being searched.
  const now = open ? JSON.stringify([tool, styleNow(), unit, doc.styles, doc.page?.sides, symbolKinds().length, unitOf(unit)?.name]) : '';
  el.hidden = !open;
  if (el.dataset.now === now) return;
  el.dataset.now = now;
  refresh(el, open && palette(tool, take));
}

function palette(tool, take) {
  const { doc } = state;
  const pen = styleNow();
  const side = sideOfStyle(doc, pen) ?? 'player';
  const ground = tint(stylesOf(doc)[pen], 0.45);
  const on = want => tool && ['kind', 'symbol', 'unit'].every(key => tool[key] === want[key]);
  const pick = want => () => take(on(want) ? null : { ...want, style: pen });
  const chosen = unit && unitOf(unit);
  return [
    h('label', {}, 'Style', choice('mark-style', pen, styleChoices(doc), v => { style = v; if (tool) take({ ...tool, style: v }); else update(); })),
    h('div', { class: 'shapes' }, ['arrow', 'arc', 'ring', 'label', 'burst', 'units'].map(kind =>
      button(kind === 'units' ? 'Counters' : KINDS[kind], pick({ kind }), on({ kind }) ? 'on' : '', { 'data-key': `mark-${kind}`, 'aria-pressed': String(Boolean(on({ kind }))) }))),
    h('b', {}, 'Unit by kind'),
    h('div', { class: 'symbols' }, symbolKinds().map(([symbol, label]) => {
      const want = { kind: 'units', symbol };
      return h('button', { type: 'button', class: on(want) ? 'on' : '', title: label, 'aria-label': label, 'data-key': `mark-symbol-${symbol}`, onclick: pick(want) },
        h('img', { src: symbolUrl(symbol, side, ground), alt: '' }));
    })),
    h('b', {}, 'Unit of the game'),
    unitField('mark-unit', unit, id => { unit = id; take(id ? { kind: 'units', unit: id, style: pen } : null); }, { side, placeholder: 'Search by name', 'aria-label': 'Unit to place' }),
    unit && button(`Place ${chosen?.name ?? unit}`, pick({ kind: 'units', unit }), on({ kind: 'units', unit }) ? 'on' : '', { 'data-key': 'mark-unit-place' })];
}

// ---- the inspector

const HELP = { arrow: 'Drag the ends and the bends on the map. Drag a round handle to add a bend.', arc: 'Drag the ends and the bend on the map.',
  ring: 'Drag the handle on its edge to resize it.' };

export function markPanel(m) {
  const { doc, sel } = state;
  const name = nameOfMark(m);
  const set = (changes, what) => setMark(m.id, changes, `${what} of ${name}`);
  const key = part => `${part}-mark-${m.id}`;
  const whole = (part, value, most, commit) => field(key(part), String(value), v => commit(Number(v)), { type: 'number', required: true, min: 1, max: most, step: part === 'count' ? 1 : 'any' });
  const tick = (part, on, text, change) => h('label', { class: 'layer' }, h('input', { type: 'checkbox', checked: on, 'data-key': key(part), onchange: e => change(e.target.checked) }), text);
  const phases = m.phases ?? [];
  // A label starts beside its mark; drawn right at the mark's place it would cover it.
  const beside = () => { const [x, y] = m.to ? half(...stops(m).slice(0, 2)) : m.at; return [x + 8, y - 8].map(v => Math.max(0, Math.round(v))); };
  const write = text => set({ text, ...(m.kind !== 'label' && text && !m.text_at && { text_at: beside() }) }, 'Set the text');
  const symbol = m.kind === 'units';
  const side = m.side ?? sideOfStyle(doc, m.style) ?? 'player';
  const bendAt = sel.part?.startsWith('via:') && m.kind === 'arrow' ? Number(sel.part.slice(4)) : null;
  const order = ids => doc.phases.map(p => p.id).filter(id => ids.includes(id));

  return [h('h5', {}, KINDS[m.kind]),
    symbol && m.unit && h('div', { class: 'who' }, card(unitOf(m.unit)), h('b', {}, unitOf(m.unit)?.name ?? m.unit), about(m.unit, unitOf(m.unit), side)),
    row('Text', field(key('text'), m.text ?? '', write)),
    row('Hover text', field(key('title'), m.title ?? '', title => set({ title }, 'Set the hover text'))),
    row('Style', choice(key('style'), m.style || styleOfSide(doc, m.side) || '', styleChoices(doc),
      v => { const to = sideOfStyle(doc, v); set({ style: v, ...(symbol && m.side && to && { side: to }) }, 'Set the style'); })),
    symbol && row('Kind', choice(key('symbol'), m.unit ? 'unit' : m.symbol ?? '', [['', 'Plain counters'], ...(m.unit ? [['unit', 'As the unit']] : []), ...symbolKinds()],
      v => { if (v !== 'unit') set({ symbol: v || null, unit: null, side: v ? side : null }, 'Set the kind'); })),
    symbol && row('Unit', unitField(key('unit'), m.unit ?? '', id => set({ unit: id || null, symbol: id ? null : m.symbol ?? null, side: id ? side : m.side ?? null }, 'Set the unit'), { side, placeholder: 'Search by name' })),
    symbol && (m.unit || m.symbol) && row('Side', choice(key('side'), side, SIDES, v => set({ side: v, ...(styleOfSide(doc, v) && { style: styleOfSide(doc, v) }) }, 'Set the side'))),
    symbol && row('Count', whole('count', m.count ?? 1, 60, count => set({ count }, 'Set the count'))),
    m.kind === 'label' && row('Size', choice(key('size'), m.size ?? 'small', ['small', 'large'], size => set({ size }, 'Set the size'))),
    m.kind === 'ring' && row('Radius', whole('r', m.r ?? 1, null, r => set({ r }, 'Set the radius'))),
    (m.kind === 'arrow' || m.kind === 'ring') && tick('dashed', Boolean(m.dashed), 'Dashed', dashed => set({ dashed }, 'Set the line')),
    row('Place', `x ${m.at[0]}, y ${m.at[1]}`),
    HELP[m.kind] && h('p', { class: 'dim' }, HELP[m.kind]),
    (doc.phases ?? []).length > 0 && [h('h5', {}, 'Shows in'),
      tick('phase-all', !phases.length, 'Every phase', on => set({ phases: on || phaseNow(doc) === null ? [] : [phaseNow(doc)] }, 'Set the phases')),
      doc.phases.map(p => tick(`phase-${p.id}`, phases.includes(p.id), `${p.id} · ${p.name}`,
        on => set({ phases: on ? order([...phases, p.id]) : phases.filter(id => id !== p.id) }, 'Set the phases')))],
    h('div', { class: 'btns' },
      bendAt !== null && button('Delete bend', () => removeBend(m.id, bendAt)),
      button('Delete mark', () => removeMark(m.id)))];
}
