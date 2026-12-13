// The map view: the stock picture with the shapes of shapes.js over it, and the gestures that edit them.
import * as api from './api.js';
import { h, s, button, refresh, toast } from './dom.js';
import { state, update, select, edit, fail } from './store.js';
import { freeId, removeItem, same, setMember, uses } from './doc.js';
import { pointer, put } from './patch.js';
import { boxOf, cutLimits, cutsNow, gripAt, isBox, moveBox, nearest, readCuts, resizeBox, stepCut, ringOn, sized, stockMap, wholeArea, within } from './boxes.js';
import { middle, overlay, sheetFrame, MARGIN } from './shapes.js';
import { addMark, DRAWN, drawnTo, movedMark, nameOfMark, newMark, markOf, removeBend, removeMark, setMark, stepPhase } from './marks.js';
import { arrivalOf, removeArrival, setArrival } from './arrivals.js';
import { planLayer } from './markshapes.js';
import { drawPalette, drawPhases, toolHint } from './plan.js';

const view = { k: 0, x: 0, y: 0, own: false };   // screen = map * k + (x, y); k 0 means "fit at the next draw"; own: the modder zoomed or panned
let drag = null;                     // the gesture under way
let draft = null;                    // what is being dragged, where it is now: {type: 'point', id, at}, {type: 'zone', id, ring}, {type: 'cut', box, snap} or {type: 'mark', mark}, each with the words for it in `said`
let tool = null;                     // 'point' or 'zone': the next click adds one; or a mark to make: {kind, style, symbol, unit} of plan.js
let planning = false;                // the palette is open
let wide = false;                    // fitted to the whole sheet, not to the playable area
let svg, hint, tools, kit, phases;

export const fitMap = () => { view.k = 0; view.own = false; wide = false; stock = []; asked = null; draft = null; outcome = null; drag = null; tool = null; };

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
  const { cut } = state.doc.map;
  const [x0, y0, x1, y1] = cut && !wide ? cut : [0, 0, ...size()];
  const [w, t] = [x1 - x0, y1 - y0];
  const edge = cut && !wide ? 30 : 12;   // room around a cut for its name and its handles
  const box = svg.getBoundingClientRect();
  view.k = Math.max(0.05, Math.min((box.width - MARGIN.x - 2 * edge) / w, (box.height - MARGIN.y - 2 * edge) / t));
  view.x = (box.width + MARGIN.x - w * view.k) / 2 - x0 * view.k;
  view.y = (box.height + MARGIN.y - t * view.k) / 2 - y0 * view.k;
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

function commit({ type, id, at, ring, box, mark, arrival }, { hit, corner, grip, part }) {
  if (type === 'mark') {
    if (!markOf(state.doc, mark.id)) { addMark(mark); return; }
    const { at: from, via, to, r, text_at } = mark;
    const places = Object.fromEntries(Object.entries({ at: from, via, to, r, text_at }).filter(([, value]) => value !== undefined));
    setMark(mark.id, places, `${part?.startsWith('mid') ? 'Bend' : part === 'r' ? 'Resize' : part === 'text' ? 'Move the text of' : 'Move'} ${nameOfMark(mark)}`);
    return;
  }
  if (type === 'arrival') { setArrival(arrivalOf(state.doc, id), part, arrival[part], `Move the ${part} of`); return; }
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
function holding({ hit, id, grip, part }, corner) {
  const { points, zones, map } = state.doc;
  const go = (at, by) => onMap([at[0] + by[0], at[1] + by[1]]);
  const placed = at => `x ${at[0]}, y ${at[1]}`;
  const whole = (box, by) => within(box, by.map(Math.round), size());
  if (hit === 'mark') {
    const from = markOf(state.doc, id);
    return by => {
      const mark = movedMark(from, part, by, go, size());
      return { type: 'mark', mark, said: part === 'r' ? `radius ${mark.r} px` : placed(part === 'text' ? mark.text_at : part === 'to' ? mark.to : mark.at) };
    };
  }
  if (hit === 'point') {
    const from = points.find(p => p.id === id).at;
    return by => { const at = go(from, by); return { type: 'point', id, at, said: placed(at) }; };
  }
  if (hit === 'arrival') {
    const from = arrivalOf(state.doc, id);
    return by => { const at = go(from[part], by); return { type: 'arrival', id, arrival: { ...from, [part]: at }, said: placed(at) }; };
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
  settleNudge();
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur();   // commits a half-typed field
  svg.setPointerCapture(e.pointerId);
  const { hit, id, grip, part } = e.target.dataset;
  const corner = e.target.dataset.corner === undefined ? undefined : Number(e.target.dataset.corner);
  const at = spot(e);
  if (!state.commenting && e.button === 0 && DRAWN.includes(tool?.kind)) {
    const mark = newMark(state.doc, tool, toMap(at));
    drag = { from: at, last: at, moved: false, holds: true, making: mark, draft: () => ({ type: 'mark', mark }) };
    return;
  }
  // A zone, an arrow and a circle move only once they are selected: before that, a drag over them moves the map.
  const large = hit === 'zone' ? !grip : hit === 'mark' && DRAWN.includes(markOf(state.doc, id)?.kind);
  const holds = !state.commenting && !tool && e.button === 0 && Boolean(hit)
    && (!large || (state.sel?.type === hit && state.sel.id === id));
  drag = { from: at, last: at, moved: false, hit, id, corner, grip, part, holds };
  if (!holds) return;
  drag.start = fromClient([e.clientX, e.clientY]);
  drag.draft = holding(drag, corner);
}

const heldAt = e => {
  if (drag.making) {
    const mark = drawnTo(drag.making, toMap(spot(e)));
    return { type: 'mark', mark, said: mark.kind === 'ring' ? `radius ${mark.r} px` : `x ${mark.to[0]}, y ${mark.to[1]}` };
  }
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
  const { hit, id, corner, moved, holds, part, making } = drag;
  if (state.commenting) { /* the click was for a comment */ }
  else if (making) {   // a press without a drag draws nothing, and the tool stays
    draft = null;
    if (moved) { commit(heldAt(e), drag); tool = null; }
  } else if (holds) {
    select(hit === 'mark' ? { type: 'mark', id, part: part?.replace('mid', 'via') } : hit === 'point' || hit === 'arrival' ? { type: hit, id } : hit === 'cut' ? { type: 'cut' } : { type: 'zone', id, corner });
    draft = null;
    if (moved || hit === 'mid' || part?.startsWith('mid')) {
      const done = heldAt(e);
      if (hit === 'cut') draft = done;   // shown until its place is known
      commit(done, drag);
    }
  } else if (!moved && tool) {
    if (tool.kind) addMark(newMark(state.doc, tool, toMap(spot(e))));
    else addAt(tool, toMap(spot(e)));
    tool = null;
  } else if (!moved) select(hit === 'zone' || hit === 'mark' ? { type: hit, id } : null);
  drag = null;
  update();
}

function cancel() {
  if (drag?.holds) draft = null;
  drag = null;
  tool = null;
  update();
}

// The arrow keys move what is selected, and with Ctrl they move the right or the bottom side of a box; Shift goes ten
// times as far. Presses that follow each other closely are one change.
let nudging = 0;
function settleNudge() {
  if (!nudging) return;
  clearTimeout(nudging);
  nudging = 0;
  const done = draft;
  draft = null;
  if (done) commit(done, { hit: done.type, grip: done.grip });
}
function nudge(e) {
  const axis = { ArrowLeft: 0, ArrowRight: 0, ArrowUp: 1, ArrowDown: 1 }[e.key];
  const { sel, doc } = state;
  if (axis === undefined || drag || !['zone', 'point', 'cut'].includes(sel?.type)) return false;
  const way = e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 1;
  e.preventDefault();
  if (sel.type === 'cut') {
    const to = cutsNow() && stepCut(cutsNow(), doc.map.cut ?? wholeArea(), axis, way, e.ctrlKey ? [2] : [0, 2]);
    if (to) setCut(to);
    else toast('This map allows no other area that way.');
    return true;
  }
  const item = doc[`${sel.type}s`].find(x => x.id === sel.id);
  if (!item || (e.ctrlKey && !(sel.type === 'zone' && isBox(item.ring)))) return true;
  const by = [0, 0].with(axis, way * (e.shiftKey ? 10 : 1));
  const grip = e.ctrlKey ? (axis ? 's' : 'e') : undefined;
  if (nudging && draft && draft.grip !== grip) settleNudge();
  const far = nudging && draft ? draft.far.map((v, i) => v + by[i]) : by;
  draft = { ...holding({ hit: sel.type, id: sel.id, grip })(far), far, grip };
  clearTimeout(nudging);
  nudging = setTimeout(settleNudge, 700);
  update();
  return true;
}

function keys(e) {
  if (!state.doc || state.tab !== 'map' || state.commenting || document.querySelector('dialog[open]')) return;
  if (e.target.closest?.('input, textarea, select')) return;
  if (nudge(e)) return;
  if (e.key === 'Escape') cancel();
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') stepPhase(e.key === 'ArrowLeft' ? -1 : 1);
  if (e.key !== 'Delete' && e.key !== 'Backspace') return;
  const { sel } = state;
  if (sel?.type === 'mark' && sel.part?.startsWith('via:')) removeBend(sel.id, Number(sel.part.slice(4)));
  else if (sel?.type === 'mark') removeMark(sel.id);
  else if (sel?.type === 'arrival' && arrivalOf(state.doc, sel.id)) removeArrival(arrivalOf(state.doc, sel.id));
  else if (sel?.type === 'zone' && sel.corner != null) removeCorner(sel.id, sel.corner);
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
  kit = h('div', { class: 'kit', hidden: true });
  phases = h('div', { class: 'planbar', hidden: true });
  el.append(h('div', { class: 'sheet' }, svg, tools, kit, hint), phases);
  addEventListener('keydown', keys);
  new ResizeObserver(resized).observe(svg.parentElement);
}

let broken = null;   // the picture address that could not be read
let under = null;    // the map position under the pointer

const said = () => (tool?.kind && !draft ? toolHint(tool) : tool && !tool.kind ? `Click the map to place the ${tool}. Esc cancels.`
  : broken === api.pictureUrl(state.doc.map.stock) ? 'The map picture could not be read.'
    : draft ? draft.said : [state.sel?.type === 'cut' && aboutCut(), under && `x ${under[0]}, y ${under[1]}`].filter(Boolean).join('  '));
const aboutCut = () => `${outcome && same(outcome.cut, state.doc.map.cut) ? outcome.text : 'Drag a handle to resize the playable area, its edge to move it; or press the arrow keys to move it, with Ctrl to resize it.'} ${cutLimits()}`;

function track(e) {
  if (!state.doc) return;
  const at = e.type === 'pointerleave' ? null : fromClient([e.clientX, e.clientY]).map(Math.round);
  under = at && at.every((v, i) => v >= 0 && v <= size()[i]) ? at : null;
  hint.textContent = said();
}

let asked = null;   // the Operation and map whose cuts and zones were asked for
let stock = [];     // the map's own zones that the document names
function readMap() {
  const now = `${state.opId} ${state.doc.map.stock}`;
  if (asked === now) return;
  asked = now;
  stock = [];
  readCuts().catch(() => {});   // a drag asks again, and says what is wrong
  if (state.doc.page?.stock_zones || state.doc.page?.map?.command_zones) {
    api.stockZones(state.opId).then(zones => { if (asked === now) { stock = zones; update(); } }, () => {});   // without them the plan still shows
  }
}

export function drawMap(el) {
  if (!svg) setUp(el);
  readMap();
  drawPhases(phases);   // before the map is fitted: they share the height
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
  picture.style.display = state.layers.Picture ? '' : 'none';
  picture.nextSibling?.remove();
  const area = doc.map.cut ?? wholeArea();
  const plan = planLayer({ toScreen, k: view.k, area, draft });
  svg.append(s('g', {}, sheetFrame(size(), toScreen, view.k, svg.getBoundingClientRect()), overlay({ toScreen, draft, playable: stockMap()?.playable, area, size: size(), plan, stock })));
  svg.setAttribute('class', tool ? 'adding' : drag && !drag.holds ? 'panning' : '');
  hint.textContent = said();

  const adder = name => button(`Add ${name}`, () => { tool = tool === name ? null : name; update(); },
    tool === name ? 'on' : '', { 'data-key': `add-${name}` });
  const onCut = state.sel?.type === 'cut';
  refresh(tools, adder('point'), adder('zone'),
    doc.marks && button('Add mark', () => { planning = !planning; if (tool?.kind) tool = null; update(); }, planning ? 'on' : '',
      { 'data-key': 'add-mark', 'aria-expanded': String(planning) }),
    button('Playable area', () => update({ sel: onCut ? null : { type: 'cut' }, layers: { ...state.layers, 'Playable area': true } }),
      onCut ? 'on' : '', { 'data-key': 'edit-cut' }),
    onCut && doc.map.cut && button('Whole map', () => setCut(null), '', { 'data-key': 'whole-map' }),
    button('+', () => zoom(1.4), '', { 'data-key': 'zoom-in', 'aria-label': 'Zoom in' }),
    button('−', () => zoom(1 / 1.4), '', { 'data-key': 'zoom-out', 'aria-label': 'Zoom out' }),
    button('Fit', () => { wide = Boolean(doc.map.cut) && !view.own && !wide; view.k = 0; view.own = false; update(); }, '',
      { 'data-key': 'zoom-fit', title: doc.map.cut ? 'Fit the playable area; again: the whole map' : 'Fit the map' }));
  const covers = Boolean(tool?.kind) && svg.clientWidth < 900;   // a narrow map needs the room while a mark is placed
  drawPalette(kit, planning && Boolean(doc.marks) && !covers, tool?.kind ? tool : null, to => {
    tool = to;
    update(to ? { layers: { ...state.layers, Marks: true } } : {});
  });
}
