// The map view: the stock picture with the shapes of shapes.js over it, and the gestures that edit them.
import * as api from './api.js';
import { h, s, button, refresh } from './dom.js';
import { state, update, select, edit } from './store.js';
import { freeId, removeItem, setMember, uses } from './doc.js';
import { pointer } from './patch.js';
import { middle, overlay, sheetFrame, MARGIN } from './shapes.js';

const view = { k: 0, x: 0, y: 0, own: false };   // screen = map * k + (x, y); k 0 means "fit at the next draw"; own: the modder zoomed or panned
let drag = null;                     // the gesture under way
let draft = null;                    // {type, id, corner, insert, at}: where the thing being dragged is now
let tool = null;                     // 'point' or 'zone': the next click adds one
let svg, hint, tools;

export const fitMap = () => { view.k = 0; view.own = false; draft = null; drag = null; tool = null; };

const stockMap = () => state.maps.find(m => m.id === state.doc.map.stock);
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

function commit({ type, id, corner, insert, at }) {
  const message = type === 'point' ? `Move point ${id}`
    : insert ? `Add a corner to zone ${id}` : `Move corner ${corner + 1} of zone ${id}`;
  edit(message, doc => {
    if (type === 'point') return setMember(doc, 'points', id, 'at', at);
    const i = doc.zones.findIndex(z => z.id === id);
    return i < 0 ? null : [{ op: insert ? 'add' : 'replace', path: pointer('zones', i, 'ring', corner), value: at }];
  });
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

function down(e) {
  if (e.button > 1) return;
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur();   // commits a half-typed field
  svg.setPointerCapture(e.pointerId);
  const { hit, id } = e.target.dataset;
  const corner = Number(e.target.dataset.corner);
  const at = spot(e);
  const holds = !state.commenting && !tool && e.button === 0 && Boolean(hit) && hit !== 'zone';
  drag = { from: at, last: at, moved: false, hit, id, corner, holds };
  if (!holds) return;
  const { points, zones } = state.doc;
  const ring = zones.find(z => z.id === id)?.ring;
  const [x, y] = toScreen(hit === 'point' ? points.find(p => p.id === id).at
    : hit === 'corner' ? ring[corner] : middle([ring[corner - 1], ring[corner % ring.length]]));
  drag.offset = [x - at[0], y - at[1]];
}

const heldAt = at => ({
  type: drag.hit === 'point' ? 'point' : 'zone', id: drag.id, corner: drag.corner, insert: drag.hit === 'mid',
  at: toMap([at[0] + drag.offset[0], at[1] + drag.offset[1]]),
});

function move(e) {
  if (!drag) return;
  const at = spot(e);
  if (!drag.moved && Math.hypot(at[0] - drag.from[0], at[1] - drag.from[1]) < 4) return;
  drag.moved = true;
  if (drag.holds) draft = heldAt(at);
  else {
    view.x += at[0] - drag.last[0];
    view.y += at[1] - drag.last[1];
    view.own = true;
  }
  drag.last = at;
  update();
}

function up(e) {
  if (!drag) return;
  const { hit, id, corner, moved, holds } = drag;
  if (state.commenting) { /* the click was for a comment */ }
  else if (holds) {
    select(hit === 'point' ? { type: 'point', id } : { type: 'zone', id, corner });
    if (moved || hit === 'mid') commit(heldAt(spot(e)));
    draft = null;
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
    : draft ? `x ${draft.at[0]}, y ${draft.at[1]}` : under ? `x ${under[0]}, y ${under[1]}` : '');

function track(e) {
  if (!state.doc) return;
  const at = e.type === 'pointerleave' ? null : fromClient([e.clientX, e.clientY]).map(Math.round);
  under = at && at.every((v, i) => v >= 0 && v <= size()[i]) ? at : null;
  hint.textContent = said();
}

export function drawMap(el) {
  if (!svg) setUp(el);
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
  svg.append(s('g', {}, sheetFrame(size(), toScreen, view.k, svg.getBoundingClientRect()), overlay({ toScreen, draft, playable: stockMap()?.playable })));
  svg.setAttribute('class', tool ? 'adding' : drag && !drag.holds ? 'panning' : '');
  hint.textContent = said();

  const adder = name => button(`Add ${name}`, () => { tool = tool === name ? null : name; update(); },
    tool === name ? 'on' : '', { 'data-key': `add-${name}` });
  refresh(tools, adder('point'), adder('zone'),
    button('+', () => zoom(1.4), '', { 'data-key': 'zoom-in', 'aria-label': 'Zoom in' }),
    button('−', () => zoom(1 / 1.4), '', { 'data-key': 'zoom-out', 'aria-label': 'Zoom out' }),
    button('Fit', () => { view.k = 0; view.own = false; update(); }, '', { 'data-key': 'zoom-fit' }));
}
