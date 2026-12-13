// Boxes on the map, [x0, y0, x1, y1] in minimap px, as the modder drags them: the playable area, and zones whose ring
// is a rectangle. A grip is named by the edges it moves: 'n', 'se' and so on.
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

// ---- the playable area: the map's own, or a cut of it, which must be one of the boxes the map allows

const allowed = new Map();   // map id: its boxes, the largest first; a promise while they are read

export const stockMap = () => state.maps.find(m => m.id === state.doc.map.stock);
export const wholeArea = () => {
  const map = stockMap();
  return map?.playable?.length ? boxOf(map.playable) : [0, 0, ...(map?.size ?? [1000, 1000])];
};

// What is known now, or undefined.
export const cutsNow = () => { const boxes = allowed.get(state.doc.map.stock); return Array.isArray(boxes) ? boxes : undefined; };

export function readCuts() {
  const id = state.doc.map.stock;
  if (!allowed.has(id)) {
    allowed.set(id, api.cuts(id).then(({ boxes }) => { allowed.set(id, boxes); update(); return boxes; },
      error => { allowed.delete(id); throw error; }));
  }
  return Promise.resolve(allowed.get(id));
}

// The allowed box whose farthest edge moves least: what the server's own check names as the nearest.
export function nearest(boxes, to) {
  const far = box => Math.max(...box.map((v, i) => Math.abs(v - to[i])));
  return boxes.reduce((best, box) => (best && far(best) <= far(box) ? best : box), undefined);
}

// The allowed box a key press leads to: the nearest with its right or bottom side farther that way (`sides` [2], or
// [0, 2] to move both). `axis` is 0 or 1, `way` -1 or 1.
export function stepCut(boxes, from, axis, way, sides) {
  const there = boxes.filter(box => sides.every(side => (box[side + axis] - from[side + axis]) * way > 0.5));
  const off = box => box.map((v, i) => Math.abs(v - from[i]));
  const worse = (a, b) => Math.max(...a) - Math.max(...b) || a.reduce((x, y) => x + y) - b.reduce((x, y) => x + y);   // then the other sides stay
  return there.reduce((best, box) => (best && worse(off(best), off(box)) <= 0 ? best : box), undefined);
}

// What the map allows, in words, when that is not what the modder would expect.
export function cutLimits() {
  const boxes = cutsNow();
  if (!boxes) return 'Reading which areas this map allows…';
  if (!boxes.length) return 'This map cannot be cut to a smaller area.';
  const room = ([x0, y0, x1, y1]) => (x1 - x0) * (y1 - y0);
  const part = room(boxes[0]) / room(wholeArea());
  return part < 1 / 4 ? `This map allows only small areas: the largest is ${sized(boxes[0])}.`
    : part < 1 / 2 ? `The largest area this map allows is ${sized(boxes[0])}.` : '';
}
