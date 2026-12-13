// Questions about the document that more than one view asks, and the patches for points and zones.
import { put, pointer, keysOf } from './patch.js';
import { has, t } from './i18n.js';

export const SIDES = ['player', 'enemy'];
export const pointIds = doc => doc.points.map(p => p.id);
export const beatsInOrder = doc => [...doc.flow.beats].sort((a, b) => (a.at_s ?? 0) - (b.at_s ?? 0));
export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export function clock(seconds) {
  const s = Math.round(seconds ?? 0);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function freeId(doc, stem) {
  const taken = new Set([...doc.points, ...doc.zones].map(x => x.id));
  let n = 1;
  while (taken.has(`${stem}_${n}`)) n += 1;
  return `${stem}_${n}`;
}

// Every string in a beat's or the recipe's params that equals `id`, as paths. Params are opaque, so a reference is
// recognised by its value alone.
function mentions(node, id, path) {
  if (node === id) return [path];
  if (node === null || typeof node !== 'object') return [];
  return Object.entries(node).flatMap(([k, v]) => mentions(v, id, [...path, k]));
}

export const refersTo = (beat, id) => mentions(beat?.params, id, []).length > 0;

// Where a point or zone is used: [{path, what, sel, tab}].
export function uses(doc, id) {
  const out = [];
  for (const side of SIDES) {
    doc.forces[side].forEach((r, i) => {
      if (r.spawn === id) {
        out.push({ path: ['forces', side, i, 'spawn'], what: t('edit.value', { what: t(`side.${side}`), value: r.unit }), sel: { type: 'row', list: `forces/${side}`, index: i }, tab: 'forces' });
      }
    });
  }
  for (const path of mentions(doc.flow.params, id, ['flow', 'params'])) {
    out.push({ path, what: t('edit.value', { what: t('mission'), value: has(`mission.${path.at(-1)}`) ? t(`mission.${path.at(-1)}`) : path.at(-1) }), sel: { type: 'flow' } });
  }
  doc.flow.beats.forEach((b, i) => {
    for (const path of mentions(b.params, id, ['flow', 'beats', i, 'params'])) {
      out.push({ path, what: t('edit.value', { what: t('beat'), value: b.label || b.id }), sel: { type: 'beat', id: b.id } });
    }
  });
  return out;
}

const find = (doc, list, id) => doc[list].findIndex(x => x.id === id);

// Rename a point or zone, and everything that names it.
export function rename(doc, list, from, to) {
  const i = find(doc, list, from);
  if (i < 0) return null;
  return [{ op: 'replace', path: pointer(list, i, 'id'), value: to },
    ...uses(doc, from).map(u => ({ op: 'replace', path: pointer(...u.path), value: to }))];
}

export function setMember(doc, list, id, key, value) {
  const i = find(doc, list, id);
  return i < 0 ? null : [put(doc[list][i], key, value, list, i)];
}

export function removeItem(doc, list, id) {
  const i = find(doc, list, id);
  return i < 0 ? null : [{ op: 'remove', path: pointer(list, i) }];
}

// What a check's `where` points at: {sel, tab}, or null when it names nothing.
export function locate(doc, where) {
  if (!where) return null;
  const [top, a, b, c] = keysOf(where);
  if (top === 'points') return { sel: doc.points[a] ? { type: 'point', id: doc.points[a].id } : null, tab: 'map' };
  if (top === 'zones') {
    const corner = b === 'ring' && c !== undefined ? Number(c) : null;
    return { sel: doc.zones[a] ? { type: 'zone', id: doc.zones[a].id, corner } : null, tab: 'map' };
  }
  if (top === 'marks') return { sel: doc.marks[a] ? { type: 'mark', id: doc.marks[a].id } : null, tab: 'map' };
  if (top === 'map' && a === 'cut') return { sel: { type: 'cut' }, tab: 'map' };
  if (top === 'arrivals') return { sel: doc.arrivals[a] ? { type: 'arrival', id: doc.arrivals[a].id } : null, tab: 'forces' };
  if (top === 'forces') return { sel: b === undefined ? null : { type: 'row', list: `forces/${a}`, index: Number(b) }, tab: 'forces' };
  if (top === 'deck') return { sel: a === undefined ? null : { type: 'row', list: 'deck', index: Number(a) }, tab: 'forces' };
  if (top === 'texts') return { sel: b === undefined ? null : { type: 'text', dict: a, token: b }, tab: 'texts' };
  if (top === 'phases') return { sel: doc.phases[a] ? { type: 'phase', id: doc.phases[a].id } : null, tab: 'phases' };
  if (['start_phase', 'objectives', 'endings', 'difficulty', 'economy'].includes(top)) return { sel: null, tab: 'phases' };
  if (top === 'brief' || top === 'implementation') return { sel: null, tab: top };
  if (top === 'flow' && a === 'beats' && doc.flow.beats[b]) return { sel: { type: 'beat', id: doc.flow.beats[b].id }, tab: 'implementation' };
  if (top === 'identity') return { sel: null, tab: 'implementation' };
  return { sel: top === 'flow' ? { type: 'flow' } : null, tab: top === 'flow' ? 'implementation' : undefined };
}
