// Boxes on the map, [x0, y0, x1, y1] in minimap px, the playable area, and zones whose ring is a
// rectangle, which the modder drags. A grip is named by the edges it moves: 'n', 'se' and so on.
import * as api from './api.js';
import { state, update } from './store.js';

const LEAST = 4;   // px: a box never gets smaller than this, or turns inside out
export const GRIPS = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];

export function boxOf(ring) {
  const [xs, ys] = [0, 1].map(i => ring.map(p => p[i]));
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export const gripAt = ([x0, y0, x1, y1], grip) => [
  grip.includes('w') ? x0 : grip.includes('e') ? x1 : (x0 + x1) / 2,
  grip.includes('n') ? y0 : grip.includes('s') ? y1 : (y0 + y1) / 2];

export function isBox(ring) {
  const [x0, y0, x1, y1] = boxOf(ring);
  return ring.length === 4 && x1 > x0 && y1 > y0
    && new Set(ring.map(p => p.join())).size === 4
    && ring.every(([x, y], i) => (x === x0 || x === x1) && (y === y0 || y === y1)
      && (x === ring[(i + 1) % 4][0]) !== (y === ring[(i + 1) % 4][1]));
}

export function resizeBox([x0, y0, x1, y1], grip, [x, y]) {
  return [grip.includes('w') ? Math.min(x, x1 - LEAST) : x0, grip.includes('n') ? Math.min(y, y1 - LEAST) : y0,
    grip.includes('e') ? Math.max(x, x0 + LEAST) : x1, grip.includes('s') ? Math.max(y, y0 + LEAST) : y1];
}

// How far something that fills `box` may move, of [dx, dy], without leaving a map of this size.
export const within = (box, by, size) => by.map((d, i) => Math.min(size[i] - box[i + 2], Math.max(-box[i], d)));
export const moveBox = (box, [dx, dy]) => [box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy];

// A rectangular ring laid on another box: each corner goes where its own edges went.
export const ringOn = (ring, box) => {
  const was = boxOf(ring);
  return ring.map(p => p.map((v, i) => (v === was[i] ? box[i] : box[i + 2])));
};

export const sized = ([x0, y0, x1, y1]) => `${Math.round(x1 - x0)} × ${Math.round(y1 - y0)} px`;
export const placed = at => `x ${Math.round(at[0])}, y ${Math.round(at[1])}`;

// ---- the playable area: the map's own, or a cut of it, which must be one of the boxes the map allows

const allowed = new Map();   // map id and layout: its boxes, the largest first; a promise while they are read

export const stockMap = () => state.maps.find(m => m.id === state.doc.map.stock);
// The document's layout of the map (map.layout; null: the map's first) and its playable ring.
export const layoutKey = () => `${state.doc.map.stock} ${state.doc.map.layout ?? ''}`;
export const playableRing = () => {
  const map = stockMap(), layout = state.doc.map.layout;
  return layout == null ? map?.playable : map?.layouts?.[layout];
};
export const wholeArea = () => {
  const ring = playableRing();
  return ring?.length ? boxOf(ring) : [0, 0, ...(stockMap()?.size ?? [1000, 1000])];
};

// What is known now, or undefined.
export const cutsNow = () => { const boxes = allowed.get(layoutKey()); return Array.isArray(boxes) ? boxes : undefined; };

export function readCuts() {
  const key = layoutKey(), { stock, layout } = state.doc.map;
  if (!allowed.has(key)) {
    allowed.set(key, api.cuts(stock, layout).then(({ boxes }) => { allowed.set(key, boxes); update(); return boxes; },
      error => { allowed.delete(key); throw error; }));
  }
  return Promise.resolve(allowed.get(key));
}

export const sameBox = (a, b) => Boolean(a && b) && a.every((v, i) => Math.abs(v - b[i]) <= 0.5);   // a document may name an edge by its whole pixel

// What a click at `at` takes: the largest allowed box there, or the next smaller one when `now` is one of them.
export function boxAt(boxes, at, now) {
  const there = boxes.filter(([x0, y0, x1, y1]) => at[0] >= x0 && at[0] <= x1 && at[1] >= y0 && at[1] <= y1);
  return there[(there.findIndex(box => sameBox(box, now)) + 1) % there.length];
}
