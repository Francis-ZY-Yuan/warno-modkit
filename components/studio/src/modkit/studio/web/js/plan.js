// What stands beside the map for the plan: the phases to step through under it, the palette to place marks from, and
// the inspector's panel for one mark.
import { h, button, choice, field, refresh, row } from './dom.js';
import { state, update } from './store.js';
import { SIDES } from './doc.js';
import { symbolKinds, symbolUrl, unitOf, about, card } from './units.js';
import { unitField } from './combo.js';
import { DRAWN, KINDS, half, marksOf, nameOfMark, phaseNow, removeBend, removeMark, setMark, showsIn, sideOfStyle, stepPhase, stops, styleOfSide, stylesOf, tint } from './marks.js';
import { has, language, t } from './i18n.js';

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
      button('‹', () => stepPhase(-1), '', { 'data-key': 'phase-back', 'aria-label': t('phase.back'), disabled: now === null }),
      h('div', { class: 'chips' }, chip(null, t('all')), phases.map(p => chip(p.id, `${p.id} · ${p.name || t('phase.noName')}`))),
      button('›', () => stepPhase(1), '', { 'data-key': 'phase-next', 'aria-label': t('phase.next'), disabled: at === phases.length - 1 })),
    phase ? h('div', { class: 'now', 'data-ptr': `/phases/${at}` },
      h('b', {}, phase.name || phase.id), phase.time && h('span', { class: 'at' }, phase.time),
      h('span', { class: phase.ends_when ? '' : 'dim' }, t('edit.value', { what: t('phase.ends'), value: phase.ends_when ? plain(phase.ends_when) : t('phase.unsaid') })))
      : h('div', { class: 'now' }, h('b', {}, t('phase.every')), h('span', { class: 'dim' }, t('plan.marks', { n: count }))));
  const chips = el.querySelector('.chips');
  chips.scrollLeft = was;
  if (shown !== String(now)) {
    el.dataset.phase = String(now);
    const on = chips.querySelector('.on');
    if (on.offsetLeft < chips.scrollLeft || on.offsetLeft + on.offsetWidth > chips.scrollLeft + chips.clientWidth) chips.scrollLeft = on.offsetLeft - 40;
  }
}

// ---- the palette

const PALETTE = ['arrow', 'arc', 'ring', 'label', 'burst', 'units'];   // the kinds of mark, as the palette orders them
let style = null;   // the style the next mark is drawn in
let unit = '';      // the real unit last picked

const styleNow = () => (style in stylesOf(state.doc) ? style : styleOfSide(state.doc, 'player') ?? Object.keys(stylesOf(state.doc))[0]);
const styleChoices = doc => Object.keys(stylesOf(doc)).map(name => {
  const side = sideOfStyle(doc, name);
  const says = has(`side.${name}`) ? t(`side.${name}`) : name === 'fires' ? t('style.fires') : name;   // the three styles every design starts with
  return [name, side && side !== name ? t('style.of', { name: says, side: t(`side.${side}`) }) : says];
});

export const toolHint = ({ kind }) => (kind === 'ring' ? t('plan.ring')
  : DRAWN.includes(kind) ? t('plan.drag') : t('plan.click', { kind: t(`mark.${kind}`) }));

// Draws the palette into `el`. `tool` is what the next gesture on the map makes, {kind, style, symbol?, unit?}; `take` sets
// it, or drops it with null.
export function drawPalette(el, open, tool, take) {
  const { doc } = state;
  // Drawn again only when something in it changed: a redraw of the map would shut the list of units being searched.
  const now = open ? JSON.stringify([language(), tool, styleNow(), unit, doc.styles, doc.page?.sides, symbolKinds().length, unitOf(unit)?.name]) : '';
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
    h('label', {}, t('style'), choice('mark-style', pen, styleChoices(doc), v => { style = v; if (tool) take({ ...tool, style: v }); else update(); })),
    h('div', { class: 'shapes' }, PALETTE.map(kind =>
      button(kind === 'units' ? t('plan.counters') : t(`mark.${kind}`), pick({ kind }), on({ kind }) ? 'on' : '', { 'data-key': `mark-${kind}`, 'aria-pressed': String(Boolean(on({ kind }))) }))),
    h('b', {}, t('plan.byKind')),
    h('div', { class: 'symbols' }, symbolKinds().map(([symbol, label]) => {
      const want = { kind: 'units', symbol };
      return h('button', { type: 'button', class: on(want) ? 'on' : '', title: label, 'aria-label': label, 'data-key': `mark-symbol-${symbol}`, onclick: pick(want) },
        h('img', { src: symbolUrl(symbol, side, ground), alt: '' }));
    })),
    h('b', {}, t('plan.byUnit')),
    unitField('mark-unit', unit, id => { unit = id; take(id ? { kind: 'units', unit: id, style: pen } : null); }, { side, placeholder: t('combo.choose'), 'aria-label': t('plan.unit') }),
    unit && button(t('plan.place', { name: chosen?.name ?? unit }), pick({ kind: 'units', unit }), on({ kind: 'units', unit }) ? 'on' : '', { 'data-key': 'mark-unit-place' })];
}

// ---- the inspector

const HELP = ['arrow', 'arc', 'ring'];   // in words: mark.<kind>.help

export function markPanel(m) {
  const { doc, sel } = state;
  const name = nameOfMark(m);
  const set = (changes, what) => setMark(m.id, changes, t('edit.value', { what: name, value: what }));
  const key = part => `${part}-mark-${m.id}`;
  const whole = (part, value, most, commit) => field(key(part), String(value), v => commit(Number(v)), { type: 'number', required: true, min: 1, max: most, step: part === 'count' ? 1 : 'any' });
  const tick = (part, on, text, change) => h('label', { class: 'layer' }, h('input', { type: 'checkbox', checked: on, 'data-key': key(part), onchange: e => change(e.target.checked) }), text);
  const phases = m.phases ?? [];
  // A label starts beside its mark; drawn right at the mark's place it would cover it.
  const beside = () => { const [x, y] = m.to ? half(...stops(m).slice(0, 2)) : m.at; return [x + 8, y - 8].map(v => Math.max(0, Math.round(v))); };
  const write = text => set({ text, ...(m.kind !== 'label' && text && !m.text_at && { text_at: beside() }) }, t('text'));
  const symbol = m.kind === 'units';
  const side = m.side ?? sideOfStyle(doc, m.style) ?? 'player';
  const bendAt = sel.part?.startsWith('via:') && m.kind === 'arrow' ? Number(sel.part.slice(4)) : null;
  const order = ids => doc.phases.map(p => p.id).filter(id => ids.includes(id));

  return [h('h5', {}, t(`mark.${m.kind}`)),
    symbol && m.unit && h('div', { class: 'who' }, card(unitOf(m.unit)), h('b', {}, unitOf(m.unit)?.name ?? m.unit), about(m.unit, unitOf(m.unit), side)),
    row(t('text'), field(key('text'), m.text ?? '', write)),
    row(t('mark.title'), field(key('title'), m.title ?? '', title => set({ title }, t('mark.title')))),
    row(t('style'), choice(key('style'), m.style || styleOfSide(doc, m.side) || '', styleChoices(doc),
      v => { const to = sideOfStyle(doc, v); set({ style: v, ...(symbol && m.side && to && { side: to }) }, t('style')); })),
    symbol && row(t('kind'), choice(key('symbol'), m.unit ? 'unit' : m.symbol ?? '', [['', t('mark.plain')], ...(m.unit ? [['unit', t('mark.asUnit')]] : []), ...symbolKinds()],
      v => { if (v !== 'unit') set({ symbol: v || null, unit: null, side: v ? side : null }, t('kind')); })),
    symbol && row(t('unit'), unitField(key('unit'), m.unit ?? '', id => set({ unit: id || null, symbol: id ? null : m.symbol ?? null, side: id ? side : m.side ?? null }, t('unit')), { side, placeholder: t('combo.choose') })),
    symbol && (m.unit || m.symbol) && row(t('side'), choice(key('side'), side, SIDES.map(x => [x, t(`side.${x}`)]), v => set({ side: v, ...(styleOfSide(doc, v) && { style: styleOfSide(doc, v) }) }, t('side')))),
    symbol && row(t('count'), whole('count', m.count ?? 1, 60, count => set({ count }, t('count')))),
    m.kind === 'label' && row(t('size'), choice(key('size'), m.size ?? 'small', [['small', t('size.small')], ['large', t('size.large')]], size => set({ size }, t('size')))),
    m.kind === 'ring' && row(t('radius'), whole('r', m.r ?? 1, null, r => set({ r }, t('radius')))),
    (m.kind === 'arrow' || m.kind === 'ring') && tick('dashed', Boolean(m.dashed), t('dashed'), dashed => set({ dashed }, t('dashed'))),
    row(t('place'), `x ${m.at[0]}, y ${m.at[1]}`),
    HELP.includes(m.kind) && h('p', { class: 'dim' }, t(`mark.${m.kind}.help`)),
    (doc.phases ?? []).length > 0 && [h('h5', {}, t('mark.showsIn')),
      tick('phase-all', !phases.length, t('phase.every'), on => set({ phases: on || phaseNow(doc) === null ? [] : [phaseNow(doc)] }, t('phases'))),
      doc.phases.map(p => tick(`phase-${p.id}`, phases.includes(p.id), `${p.id} · ${p.name}`,
        on => set({ phases: on ? order([...phases, p.id]) : phases.filter(id => id !== p.id) }, t('phases'))))],
    h('div', { class: 'btns' },
      bendAt !== null && button(t('mark.unbend'), () => removeBend(m.id, bendAt)),
      button(t('mark.delete'), () => removeMark(m.id)))];
}
