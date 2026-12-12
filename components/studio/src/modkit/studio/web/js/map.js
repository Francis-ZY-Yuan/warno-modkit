// The map view: the stock picture with the shapes of shapes.js over it, and the gestures that edit them.
import * as api from './api.js';
import { h, s, button, refresh, toast } from './dom.js';
import { state, update, select, edit, fail } from './store.js';
import { freeId, removeItem, same, setMember, uses } from './doc.js';
import { pointer, put } from './patch.js';
import { boxOf, cutLimits, cutsNow, gripAt, moveBox, nearest, readCuts, resizeBox, ringOn, sized, stockMap, wholeArea, within } from './boxes.js';
import { middle, overlay, sheetFrame, MARGIN } from './shapes.js';

const view = { k: 0, x: 0, y: 0, own: false };   // screen = map * k + (x, y); k 0 means "fit at the next draw"; own: the modder zoomed or panned
let drag = null;                     // the gesture under way
let draft = null;                    // what is being dragged, where it is now: {type: 'point', id, at}, {type: 'zone', id, ring} or {type: 'cut', box, snap}, each with the words for it in `said`
let tool = null;                     // 'point' or 'zone': the next click adds one
let svg, hint, tools;

export const fitMap = () => { view.k = 0; view.own = false; draft = null; outcome = null; drag = null; tool = null; };

const size = () => stockMap()?.size ?? [1000, 1000];
const toScreen = ([x, y]) => [x * view.k + view.x, y * view.k + view.y];
const onMap = at => size().map((most, i) => Math.round(Math.min(most, Math.max(0, at[i]))));
const toMap = ([x, y]) => onMap([(x - view.x) / view.k, (y - view.y) / view.k]);
const spot = e => { const box = svg.getBoundingClientRect(); return [e.clientX - box.left, e.clientY - box.top]; };

// Between map positions and the window, for the comments' pins.
export function toClient(at) {
  const box = svg.getBoundingClientRect();
  const [x, y] = toScreen(at);
  return [x + box.left, y + box.top];
}
export function fromClient([x, y]) {
  const box = svg.getBoundingClientRect();
  return [(x - box.left - view.x) / view.k, (y - box.top - view.y) / view.k];
}

function fit() {
  const [w, t] = size();
  const box = svg.getBoundingClientRect();
  view.k = Math.max(0.05, Math.min((box.width - MARGIN.x - 12) / w, (box.height - MARGIN.y - 12) / t));
  view.x = (box.width + MARGIN.x - 12 - w * view.k) / 2;
  view.y = (box.height + MARGIN.y - 12 - t * view.k) / 2;
}

function zoom(factor, at) {
  const box = svg.getBoundingClientRect();
  const [cx, cy] = at ?? [box.width / 2, box.height / 2];
  const k = Math.min(40, Math.max(0.1, view.k * factor));
  view.x = cx - (cx - view.x) * k / view.k;
  view.y = cy - (cy - view.y) * k / view.k;
  view.k = k;
  view.own = true;
  update();
}

// ---- edits

function commit({ type, id, at, ring, box }, { hit, corner, grip }) {
  if (type === 'cut') { settleCut(box); return; }
  const message = type === 'point' ? `Move point ${id}` : hit === 'mid' ? `Add a corner to zone ${id}`
    : hit === 'corner' ? `Move corner ${corner + 1} of zone ${id}` : `${grip ? 'Resize' : 'Move'} zone ${id}`;
  const [key, value] = type === 'point' ? ['at', at] : ['ring', ring];
  edit(message, doc => (same(doc[`${type}s`].find(x => x.id === id)?.[key], value) ? null : setMember(doc, `${type}s`, id, key, value)));
}

// null: the whole map.
export function setCut(box) {
  edit(box ? `Set the playable area to ${sized(box)}` : 'Play on the whole map', doc => [put(doc.map, 'cut', box, 'map')]);
}

let outcome = null;   // {cut, text}: what the last drag of the playable area came to
// Only some boxes can be cut out of a map, so the one the modder let go of gives way to the nearest of them.
async function settleCut(box) {
  const { opId } = state;
  const mine = draft;
  const boxes = await readCuts().catch(fail);
  if (draft === mine) draft = null;
  if (state.opId !== opId) return;
  update();
  const to = boxes && nearest(boxes, box);
  if (!to) { if (boxes) toast(cutLimits()); return; }
  const off = Math.max(...to.map((v, i) => Math.abs(v - box[i])));
  outcome = { cut: to, text: same(to, state.doc.map.cut) ? 'The playable area stays as it was: no other area this map allows is nearer.'
    : off > 2 ? `Set to ${sized(to)}, the nearest area this map allows.` : `Set to ${sized(to)}.` };
  if (same(to, state.doc.map.cut)) update();
  else setCut(to);
}

function addAt(type, at) {
  const id = freeId(state.doc, type.toUpperCase());
  const r = Math.min(...size()) / 16;
  const value = type === 'point' ? { id, at, label: '' }
    : { id, kind: 'command', side: 'player', points: 1,
      ring: [[-r, -r], [r, -r], [r, r], [-r, r]].map(([dx, dy]) => onMap([at[0] + dx, at[1] + dy])) };
  edit(`Add ${type} ${id}`, () => [{ op: 'add', path: `/${type}s/-`, value }]);
  select({ type, id });
}

// A corner on the longest side, in its middle: from then on each corner of the zone moves by itself.
export function addCorner(id) {
  edit(`Add a corner to zone ${id}`, doc => {
    const ring = doc.zones.find(z => z.id === id)?.ring;
    if (!ring) return null;
    const ends = i => [ring[i], ring[(i + 1) % ring.length]];
    const long = i => { const [a, b] = ends(i); return Math.hypot(a[0] - b[0], a[1] - b[1]); };
    const at = ring.reduce((best, _, i) => (long(i) > long(best) ? i : best), 0);
    return setMember(doc, 'zones', id, 'ring', ring.toSpliced(at + 1, 0, onMap(middle(ends(at)))));
  });
}

export function removeCorner(id, corner) {
  select({ type: 'zone', id });
  edit(`Delete corner ${corner + 1} of zone ${id}`, doc => {
    const i = doc.zones.findIndex(z => z.id === id);
    return !(doc.zones[i]?.ring.length > 3) ? null : [{ op: 'remove', path: pointer('zones', i, 'ring', corner) }];
  });
}

export function removeItemAsked(type, id) {
  const used = uses(state.doc, id).length;
  if (used && !confirm(`${id} is used in ${used} place${used > 1 ? 's' : ''}, which will no longer find it. Delete it?`)) return;
  select(null);
  edit(`Delete ${type} ${id}`, doc => removeItem(doc, `${type}s`, id));
}

// ---- gestures

// What the pointer took hold of, as a function from how far it went, in map px, to the draft.
function holding({ hit, id, grip }, corner) {
  const { points, zones, map } = state.doc;
  const go = (at, by) => onMap([at[0] + by[0], at[1] + by[1]]);
  const placed = at => `x ${at[0]}, y ${at[1]}`;
  const whole = (box, by) => within(box, by.map(Math.round), size());
  if (hit === 'point') {
    const from = points.find(p => p.id === id).at;
    return by => { const at = go(from, by); return { type: 'point', id, at, said: placed(at) }; };
  }
  if (hit === 'cut') {
    const from = map.cut ?? wholeArea();
    return by => {
      const box = grip ? resizeBox(from, grip, go(gripAt(from, grip), by)) : moveBox(from, whole(from, by));
      const snap = cutsNow() && nearest(cutsNow(), box);
      return { type: 'cut', box, snap, said: snap ? `Nearest area this map allows: ${sized(snap)}. ${cutLimits()}` : `${sized(box)}. ${cutLimits()}` };
    };
  }
  const { ring } = zones.find(z => z.id === id);
  const box = boxOf(ring);
  const zone = (to, at) => ({ type: 'zone', id, ring: to, said: at ? placed(at) : `${id}: ${sized(boxOf(to))}` });
  if (grip) return by => zone(ringOn(ring, resizeBox(box, grip, go(gripAt(box, grip), by))));
  if (hit === 'zone') return by => { const d = whole(box, by); return zone(ring.map(([x, y]) => [x + d[0], y + d[1]])); };
  if (hit === 'corner') return by => { const at = go(ring[corner], by); return zone(ring.with(corner, at), at); };
  const from = middle([ring[corner - 1], ring[corner % ring.length]]);
  return by => { const at = go(from, by); return zone(ring.toSpliced(corner, 0, at), at); };
}

function down(e) {
  if (e.button > 1 || !e.isPrimary) return;
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur();   // commits a half-typed field
  svg.setPointerCapture(e.pointerId);
  const { hit, id, grip } = e.target.dataset;
  const corner = e.target.dataset.corner === undefined ? undefined : Number(e.target.dataset.corner);
  const at = spot(e);
  // A zone moves only once it is selected: before that, a drag over it moves the map.
  const holds = !state.commenting && !tool && e.button === 0 && Boolean(hit)
    && (hit !== 'zone' || grip || (state.sel?.type === 'zone' && state.sel.id === id));
  drag = { from: at, last: at, moved: false, hit, id, corner, grip, holds };
  if (!holds) return;
  drag.start = fromClient([e.clientX, e.clientY]);
  drag.draft = holding(drag, corner);
}

const heldAt = e => {
  const now = fromClient([e.clientX, e.clientY]);
  return drag.draft([now[0] - drag.start[0], now[1] - drag.start[1]]);
};

function move(e) {
  if (!drag || !e.isPrimary) return;
  const at = spot(e);
  if (!drag.moved && Math.hypot(at[0] - drag.from[0], at[1] - drag.from[1]) < 4) return;
  drag.moved = true;
  if (drag.holds) draft = heldAt(e);
  else {
    view.x += at[0] - drag.last[0];
    view.y += at[1] - drag.last[1];
    view.own = true;
  }
  drag.last = at;
  update();
}

function up(e) {
  if (!drag || !e.isPrimary) return;
  const { hit, id, corner, moved, holds } = drag;
  if (state.commenting) { /* the click was for a comment */ }
  else if (holds) {
    select(hit === 'point' ? { type: 'point', id } : hit === 'cut' ? { type: 'cut' } : { type: 'zone', id, corner });
    draft = null;
    if (moved || hit === 'mid') {
      const done = heldAt(e);
      if (hit === 'cut') draft = done;   // shown until its place is known
      commit(done, drag);
    }
  } else if (!moved && tool) {
    addAt(tool, toMap(spot(e)));
    tool = null;
  } else if (!moved) select(hit === 'zone' ? { type: 'zone', id } : null);
  drag = null;
  update();
}

function cancel() {
  if (drag?.holds) draft = null;
  drag = null;
  tool = null;
  update();
}

function keys(e) {
  if (!state.doc || state.tab !== 'map' || state.commenting || document.querySelector('dialog[open]')) return;
  if (e.target.closest?.('input, textarea, select')) return;
  if (e.key === 'Escape') cancel();
  if (e.key !== 'Delete' && e.key !== 'Backspace') return;
  const { sel } = state;
  if (sel?.type === 'zone' && sel.corner != null) removeCorner(sel.id, sel.corner);
  else if (sel?.type === 'point' || sel?.type === 'zone') removeItemAsked(sel.type, sel.id);
}

// ---- drawing

// The space for the map changed: fit the map again, or keep the modder's zoom and what is in the middle.
let room = null;
function resized() {
  const { width, height } = svg.getBoundingClientRect();
  if (!width || !height) return;   // another tab is open
  if (!view.own) view.k = 0;
  else if (room) {
    view.x += (width - room.width) / 2;
    view.y += (height - room.height) / 2;
  }
  room = { width, height };
  update();
}

function setUp(el) {
  svg = s('svg', { onpointerdown: down, onpointermove: move, onpointerup: up, onpointercancel: cancel, 'aria-label': 'Map' });
  svg.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * 0.0015), spot(e)); }, { passive: false });
  svg.addEventListener('pointermove', track);
  svg.addEventListener('pointerleave', track);
  hint = h('div', { class: 'hint' });
  tools = h('div', { class: 'tools' });
  el.append(svg, tools, hint);
  addEventListener('keydown', keys);
  new ResizeObserver(resized).observe(el);
}

let broken = null;   // the picture address that could not be read
let under = null;    // the map position under the pointer

const said = () => (tool ? `Click the map to place the ${tool}. Esc cancels.`
  : broken === api.pictureUrl(state.doc.map.stock) ? 'The map picture could not be read.'
    : draft ? draft.said : [state.sel?.type === 'cut' && aboutCut(), under && `x ${under[0]}, y ${under[1]}`].filter(Boolean).join('  '));
const aboutCut = () => `${outcome && same(outcome.cut, state.doc.map.cut) ? outcome.text : 'Drag a handle to resize the playable area, its edge to move it.'} ${cutLimits()}`;

function track(e) {
  if (!state.doc) return;
  const at = e.type === 'pointerleave' ? null : fromClient([e.clientX, e.clientY]).map(Math.round);
  under = at && at.every((v, i) => v >= 0 && v <= size()[i]) ? at : null;
  hint.textContent = said();
}

let asked = null;   // the map whose cuts were asked for
export function drawMap(el) {
  if (!svg) setUp(el);
  if (asked !== state.doc.map.stock) {
    asked = state.doc.map.stock;
    readCuts().catch(() => {});   // a drag asks again, and says what is wrong
  }
  if (!view.k) fit();
  const { doc } = state;
  const href = api.pictureUrl(doc.map.stock);
  let picture = svg.querySelector('image');
  if (picture?.getAttribute('href') !== href) {
    const [w, t] = size();
    picture = s('image', { href, width: w, height: t, preserveAspectRatio: 'none',
      onerror: () => { broken = href; update(); }, onload: () => { broken = null; update(); } });
    svg.replaceChildren(picture);
  }
  picture.setAttribute('transform', `translate(${view.x} ${view.y}) scale(${view.k})`);
  picture.nextSibling?.remove();
  svg.append(s('g', {}, sheetFrame(size(), toScreen, view.k, svg.getBoundingClientRect()), overlay({ toScreen, draft, playable: stockMap()?.playable, area: state.doc.map.cut ?? wholeArea(), size: size() })));
  svg.setAttribute('class', tool ? 'adding' : drag && !drag.holds ? 'panning' : '');
  hint.textContent = said();

  const adder = name => button(`Add ${name}`, () => { tool = tool === name ? null : name; update(); },
    tool === name ? 'on' : '', { 'data-key': `add-${name}` });
  const onCut = state.sel?.type === 'cut';
  refresh(tools, adder('point'), adder('zone'),
    button('Playable area', () => update({ sel: onCut ? null : { type: 'cut' }, layers: { ...state.layers, 'Playable area': true } }),
      onCut ? 'on' : '', { 'data-key': 'edit-cut' }),
    onCut && doc.map.cut && button('Whole map', () => setCut(null), '', { 'data-key': 'whole-map' }),
    button('+', () => zoom(1.4), '', { 'data-key': 'zoom-in', 'aria-label': 'Zoom in' }),
    button('−', () => zoom(1 / 1.4), '', { 'data-key': 'zoom-out', 'aria-label': 'Zoom out' }),
    button('Fit', () => { view.k = 0; view.own = false; update(); }, '', { 'data-key': 'zoom-fit' }));
}
