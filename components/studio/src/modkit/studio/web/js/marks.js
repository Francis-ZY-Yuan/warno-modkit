// The plan: the document's marks (Contract 5), what shows in which phase, the colours, and the changes to a mark.
// Nothing here draws: markshapes.js does. A mark may lack any field but id, kind and at.
import { edit, select, state, update } from './store.js';
import { pointer, put } from './patch.js';
import { same } from './doc.js';
import { within } from './boxes.js';
import { t } from './i18n.js';

export const KINDS = ['units', 'arrow', 'arc', 'ring', 'burst', 'label'];   // in words: mark.<kind>, and mark.<kind>.name for one mark
export const DRAWN = ['arrow', 'arc', 'ring'];   // drawn by dragging; the others are placed with a click
const STYLES = { player: '#4e92e3', enemy: '#e2543e', fires: '#e9a53b' };

export const marksOf = doc => doc.marks ?? [];
export const markOf = (doc, id) => marksOf(doc).find(m => m.id === id);
export const nameOfMark = m => t(`mark.${m.kind}.name`, { name: m.text || m.unit || m.id });

// ---- phases

// The phase the map shows; null: all of them. An Operation opens at its start phase, as its authoring page does.
export function phaseNow(doc) {
  const ids = (doc.phases ?? []).map(p => p.id);
  if (state.phase === null || !ids.length) return null;
  return [state.phase, doc.start_phase].find(id => ids.includes(id)) ?? ids[0];
}

export const showsIn = (m, phase) => phase === null || !m.phases?.length || m.phases.includes(phase);

export function stepPhase(by) {
  const ids = [null, ...(state.doc.phases ?? []).map(p => p.id)];
  const to = ids.indexOf(phaseNow(state.doc)) + by;
  if (to >= 0 && to < ids.length) update({ phase: ids[to] });
}

// ---- styles: a name and its colour, and the one each side is drawn in

export const stylesOf = doc => (Object.keys(doc.styles ?? {}).length ? doc.styles : STYLES);
export function styleOfSide(doc, side) {
  const name = doc.page?.sides?.[side] ?? side;
  return name in stylesOf(doc) ? name : null;
}
export const sideOfStyle = (doc, style) => ['player', 'enemy'].find(side => styleOfSide(doc, side) === style) ?? null;
export function colourOf(doc, m) {
  const styles = stylesOf(doc);
  return styles[m.style] ?? styles[styleOfSide(doc, m.side)] ?? Object.values(styles)[0];
}
// The colour mixed `part` of the way to white (`to` 0: to black): words on the map, and a symbol's ground.
export const tint = (colour, part = 0.35, to = 255) => `#${[1, 3, 5].map(i => {
  const v = parseInt(colour.slice(i, i + 2), 16);
  return Math.round(v + (to - v) * part).toString(16).padStart(2, '0');
}).join('')}`;

// The theme's colours of the two sides, as CSS, where the Operation draws a side in another: its zones then match its marks.
export const sideColours = doc => [['player', 'friend'], ['enemy', 'foe']].map(([side, name]) => {
  const colour = stylesOf(doc)[styleOfSide(doc, side)];
  return colour && colour !== STYLES[side] ? `--${name}:${tint(colour)};--${name}-fill:${colour};--${name}-deep:${tint(colour, 0.6, 0)};` : '';
}).join('');

// ---- places

const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
export const half = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
export const stops = m => [m.at, ...(m.via ?? []), ...(m.to ? [m.to] : [])];
const bend = (a, b) => { const [x, y] = half(a, b); return [Math.round(x + (b[1] - a[1]) / 4), Math.round(y - (b[0] - a[0]) / 4)]; };

// The mark as it is once `part` of it went `by` map px; no part: the whole mark. `go(at, by)` keeps a place on the map.
export function movedMark(m, part, by, go, size) {
  const [name, index] = (part ?? '').split(':');
  const i = Number(index);
  if (name === 'at' || name === 'to') return { ...m, [name]: go(m[name], by) };
  if (name === 'text') return { ...m, text_at: go(m.text_at ?? m.at, by) };
  if (name === 'via') return { ...m, via: m.via.with(i, go(m.via[i], by)) };
  if (name === 'mid') return { ...m, via: (m.via ?? []).toSpliced(i, 0, go(half(stops(m)[i], stops(m)[i + 1]), by)) };
  if (name === 'r') return { ...m, r: Math.max(1, Math.round(Math.hypot(m.r + by[0], by[1]))) };
  const all = stops(m);
  const [xs, ys] = [0, 1].map(axis => all.map(p => p[axis]));
  const [dx, dy] = within([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], by.map(Math.round), size);
  const shift = p => [p[0] + dx, p[1] + dy];
  return { ...m, at: shift(m.at), ...(m.via?.length && { via: m.via.map(shift) }), ...(m.to && { to: shift(m.to) }),
    ...(m.text_at && { text_at: shift(m.text_at) }) };
}

// A mark being drawn, from where the pointer went down to where it is.
export function drawnTo(m, at) {
  if (m.kind === 'ring') return { ...m, r: Math.max(1, Math.round(far(m.at, at))) };
  return { ...m, to: at, ...(m.kind === 'arc' && { via: [bend(m.at, at)] }) };
}

// ---- changes

function freeId(doc) {
  const taken = new Set(marksOf(doc).map(m => m.id));
  let n = taken.size + 1;
  while (taken.has(`m${n}`)) n += 1;
  return `m${n}`;
}

// What the palette makes, at a place: it shows in the phase that is being looked at.
export function newMark(doc, { kind, style, symbol, unit }, at) {
  const phase = phaseNow(doc);
  const side = sideOfStyle(doc, style) ?? 'player';
  return { id: freeId(doc), kind, at, style, phases: phase === null ? [] : [phase],
    ...(kind === 'units' && (unit || symbol) && { side, ...(unit ? { unit } : { symbol }) }),
    ...(kind === 'label' && { text: t('mark.newLabel') }) };
}

export function addMark(m) {
  edit(t('edit.mark.add', { name: nameOfMark(m) }), () => [{ op: 'add', path: '/marks/-', value: m }]);
  select({ type: 'mark', id: m.id });
}

// Change members of a mark, in one step; what stays the same is left alone.
export function setMark(id, changes, message) {
  edit(message, doc => {
    const i = marksOf(doc).findIndex(m => m.id === id);
    const now = doc.marks?.[i];
    return now && Object.entries(changes).filter(([key, value]) => !same(now[key], value)).map(([key, value]) => put(now, key, value, 'marks', i));
  });
}

export function removeMark(id) {
  const m = markOf(state.doc, id);
  if (!m) return;
  select(null);
  edit(t('edit.mark.delete', { name: nameOfMark(m) }), doc => [{ op: 'remove', path: pointer('marks', marksOf(doc).findIndex(it => it.id === id)) }]);
}

export function removeBend(id, i) {
  const m = markOf(state.doc, id);
  if (m?.kind !== 'arrow' || !m.via?.[i]) return;
  select({ type: 'mark', id });
  setMark(id, { via: m.via.toSpliced(i, 1) }, t('edit.mark.unbend', { name: nameOfMark(m) }));
}
