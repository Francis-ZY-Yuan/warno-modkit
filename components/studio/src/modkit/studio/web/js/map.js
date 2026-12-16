// The map view: the stock picture with the shapes of shapes.js over it, and the gestures that edit them.
import * as api from './api.js';
import { h, s, button, refresh, toast } from './dom.js';
import { state, update, select, edit, fail } from './store.js';
import { freeId, removeItem, same, setMember, uses } from './doc.js';
import { pointer, put } from './patch.js';
import { boxAt, boxOf, cutsNow, gripAt, isBox, layoutKey, playableRing, readCuts, placed, resizeBox, ringOn, sameBox, sized, stockMap, wholeArea, within } from './boxes.js';
import { areas, drawAreas, reveal } from './areas.js';
import { middle, overlay, sheetFrame, MARGIN } from './shapes.js';
import { addMark, DRAWN, drawnTo, movedMark, nameOfMark, newMark, markOf, removeBend, removeMark, setMark, stepPhase } from './marks.js';
import { arrivalOf, removeArrival, setArrival } from './arrivals.js';
import { planLayer } from './markshapes.js';
import { placeAt } from './places.js';
import { drawPalette, drawPhases, toolHint } from './plan.js';
import { t } from './i18n.js';

const view = { k: 0, x: 0, y: 0, own: false };   // screen = map * k + (x, y); k 0 means "fit at the next draw"; own: the modder zoomed or panned
let drag = null;                     // the gesture under way
let draft = null;                    // what is being dragged, where it is now: {type: 'point', id, at}, {type: 'zone', id, ring} or {type: 'mark', mark}, each with the words for it in `said`
let tool = null;                     // 'point' or 'zone': the next click adds one; {place}: it says where that place is; or a mark to make: {kind, style, symbol, unit} of plan.js
let planning = false;                // the palette is open
let wide = false;                    // fitted to the whole sheet, not to the playable area
let svg, hint, tools, kit, phases, list;

// The next click on the map says where the place `name` is; null: none.
export const placeNext = name => { tool = name ? { place: name } : null; update(); };
export const placing = () => tool?.place;

export const fitMap = () => { view.k = 0; view.own = false; wide = false; stock = []; asked = null; draft = null; offer = null; drag = null; tool = null; };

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
  const beside = chose ? tools.offsetWidth : 0;   // the buttons must not cover an area to choose
  view.k = Math.max(0.05, Math.min((box.width - beside - MARGIN.x - 2 * edge) / w, (box.height - MARGIN.y - 2 * edge) / t));
  view.x = (box.width + beside + MARGIN.x - w * view.k) / 2 - x0 * view.k;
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

function commit({ type, id, at, ring, mark, arrival }, { hit, corner, grip, part }) {
  if (type === 'mark') {
    if (!markOf(state.doc, mark.id)) { addMark(mark); return; }
    const { at: from, via, to, r, text_at } = mark;
    const places = Object.fromEntries(Object.entries({ at: from, via, to, r, text_at }).filter(([, value]) => value !== undefined));
    const name = nameOfMark(mark);
    setMark(mark.id, places, part?.startsWith('mid') ? t('edit.mark.bend', { name }) : part === 'r' ? t('edit.mark.resize', { name })
      : part === 'text' ? t('edit.mark.moveText', { name }) : t('edit.mark.move', { name }));
    return;
  }
  if (type === 'arrival') { setArrival(arrivalOf(state.doc, id), part, arrival[part], t(`edit.arrival.${part}`, { id })); return; }
  const message = type === 'point' ? t('edit.point.move', { id }) : hit === 'mid' ? t('edit.zone.corner', { id })
    : hit === 'corner' ? t('edit.zone.moveCorner', { id, corner: corner + 1 }) : grip ? t('edit.zone.resize', { id }) : t('edit.zone.move', { id });
  const [key, value] = type === 'point' ? ['at', at] : ['ring', ring];
  edit(message, doc => (same(doc[`${type}s`].find(x => x.id === id)?.[key], value) ? null : setMember(doc, `${type}s`, id, key, value)));
}

// null: the whole map.
export function setCut(box) {
  edit(box ? t('edit.cut', { size: sized(box) }) : t('area.whole'), doc => [put(doc.map, 'cut', box, 'map')]);
}

let offer = null;     // the allowed area outlined on the map: its row in the list, or the map under the pointer, is pointed at
let chose = false;    // whether the list of areas was open at the last draw
const choosing = () => state.sel?.type === 'cut' && !tool && !state.commenting;
const show = box => { if (box !== offer) { offer = box; update(); } };

function chooseArea(box) {
  offer = null;
  if (box ? sameBox(box, state.doc.map.cut) : !state.doc.map.cut) update();
  else setCut(box);
}

function addAt(type, at) {
  const id = freeId(state.doc, type.toUpperCase());
  const r = Math.min(...size()) / 16;
  const value = type === 'point' ? { id, at, label: '' }
    : { id, kind: 'command', side: 'player', points: 1,
      ring: [[-r, -r], [r, -r], [r, r], [-r, r]].map(([dx, dy]) => onMap([at[0] + dx, at[1] + dy])) };
  edit(t(`edit.${type}.add`, { id }), () => [{ op: 'add', path: `/${type}s/-`, value }]);
  select({ type, id });
}

// A corner on the longest side, in its middle: from then on each corner of the zone moves by itself.
export function addCorner(id) {
  edit(t('edit.zone.corner', { id }), doc => {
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
  edit(t('edit.zone.deleteCorner', { corner: corner + 1, id }), doc => {
    const i = doc.zones.findIndex(z => z.id === id);
    return !(doc.zones[i]?.ring.length > 3) ? null : [{ op: 'remove', path: pointer('zones', i, 'ring', corner) }];
  });
}

export function removeItemAsked(type, id) {
  const used = uses(state.doc, id).length;
  if (used && !confirm(t('map.used', { id, n: used }))) return;
  select(null);
  edit(t(`edit.${type}.delete`, { id }), doc => removeItem(doc, `${type}s`, id));
}

// ---- gestures

// What the pointer took hold of, as a function from how far it went, in map px, to the draft.
function holding({ hit, id, grip, part }, corner) {
  const { points, zones } = state.doc;
  const go = (at, by) => onMap([at[0] + by[0], at[1] + by[1]]);

  const whole = (box, by) => within(box, by.map(Math.round), size());
  if (hit === 'mark') {
    const from = markOf(state.doc, id);
    return by => {
      const mark = movedMark(from, part, by, go, size());
      return { type: 'mark', mark, said: part === 'r' ? t('map.radius', { r: mark.r }) : placed(part === 'text' ? mark.text_at : part === 'to' ? mark.to : mark.at) };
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
  const { id, grip, part } = e.target.dataset;
  const hit = choosing() ? undefined : e.target.dataset.hit;   // then a click takes an area, whatever lies there
  const corner = e.target.dataset.corner === undefined ? undefined : Number(e.target.dataset.corner);
  const at = spot(e);
  if (!state.commenting && e.button === 0 && DRAWN.includes(tool?.kind)) {
    const mark = newMark(state.doc, tool, toMap(at));
    drag = { from: at, last: at, moved: false, holds: true, making: mark, draft: () => ({ type: 'mark', mark }) };
    return;
  }
  // A zone, an arrow and a circle move only once they are selected: before that, a drag over them moves the map.
  const large = hit === 'zone' ? !grip : hit === 'mark' && DRAWN.includes(markOf(state.doc, id)?.kind);
  const holds = !state.commenting && !tool && e.button === 0 && Boolean(hit) && hit !== 'cut'
    && (!large || (state.sel?.type === hit && state.sel.id === id));
  drag = { from: at, last: at, moved: false, hit, id, corner, grip, part, holds };
  if (!holds) return;
  drag.start = fromClient([e.clientX, e.clientY]);
  drag.draft = holding(drag, corner);
}

const heldAt = e => {
  if (drag.making) {
    const mark = drawnTo(drag.making, toMap(spot(e)));
    return { type: 'mark', mark, said: mark.kind === 'ring' ? t('map.radius', { r: mark.r }) : placed(mark.to) };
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
    select(hit === 'mark' ? { type: 'mark', id, part: part?.replace('mid', 'via') } : hit === 'point' || hit === 'arrival' ? { type: hit, id } : { type: 'zone', id, corner });
    draft = null;
    if (moved || hit === 'mid' || part?.startsWith('mid')) commit(heldAt(e), drag);
  } else if (!moved && tool) {
    const [made, at] = [tool, toMap(spot(e))];
    tool = null;   // before the edit: an answered place may ask for the next
    if (made.place) placeAt(made.place, at);
    else if (made.kind) addMark(newMark(state.doc, made, at));
    else addAt(made, at);
  } else if (!moved && choosing()) {
    const box = boxAt(areas(), toMap(spot(e)), state.doc.map.cut);
    if (box) chooseArea(box);
  } else if (!moved) select(hit === 'zone' || hit === 'mark' ? { type: hit, id } : hit === 'cut' ? { type: 'cut' } : null);
  drag = null;
  update();
}

function cancel() {
  if (drag?.holds) draft = null;
  else if (choosing()) select(null);
  drag = null;
  tool = null;
  update();
}

// The arrow keys move the selected zone or point, and with Ctrl the right or the bottom side of a zone that is a box; Shift goes ten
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
  if (axis === undefined || drag || !['zone', 'point'].includes(sel?.type)) return false;
  const way = e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 1;
  e.preventDefault();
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
  svg = s('svg', { onpointerdown: down, onpointermove: move, onpointerup: up, onpointercancel: cancel });
  svg.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * 0.0015), spot(e)); }, { passive: false });
  svg.addEventListener('pointermove', track);
  svg.addEventListener('pointerleave', track);
  hint = h('div', { class: 'hint' });
  tools = h('div', { class: 'tools' });
  kit = h('div', { class: 'kit', hidden: true });
  phases = h('div', { class: 'planbar', hidden: true });
  list = h('div', { class: 'areas', hidden: true, 'data-ptr': '/map/cut' });
  el.append(h('div', { class: 'table' }, h('div', { class: 'sheet' }, svg, tools, kit, hint), list), phases);
  addEventListener('keydown', keys);
  new ResizeObserver(resized).observe(svg.parentElement);
}

// The satellite picture, or the game's own map, on which the roads and the villages are plain to see.
const pictured = () => api.pictureUrl(state.doc.map.stock, state.roads);

let broken = null;   // the picture address that could not be read
let under = null;    // the map position under the pointer

const said = () => (tool?.place ? t('map.placeHint', { name: tool.place }) : tool?.kind && !draft ? toolHint(tool) : tool && !tool.kind ? t(`map.hint.${tool}`)
  : broken === pictured() ? t('map.noPicture')
    : draft ? draft.said : [state.sel?.type === 'cut' ? aboutCut() : under && placed(under)].filter(Boolean).join('  '));
const aboutCut = () => (!cutsNow() ? t('areas.reading') : offer ? (sameBox(offer, state.doc.map.cut) ? t('map.areaNow', { size: sized(offer) }) : t('map.areaClick', { size: sized(offer) }))
  : t('map.areaChoose'));

function track(e) {
  if (!state.doc) return;
  const at = e.type === 'pointerleave' ? null : fromClient([e.clientX, e.clientY]).map(Math.round);
  under = at && at.every((v, i) => v >= 0 && v <= size()[i]) ? at : null;
  if (choosing() && !drag) {
    const box = under ? boxAt(areas(), under, state.doc.map.cut) ?? null : null;
    if (box !== offer) { show(box); if (box) setTimeout(() => reveal(box)); }
  }
  hint.textContent = said();
}

let asked = null;   // the Operation and map layout whose cuts and zones were asked for
let stock = [];     // the map's own zones that the document names
function readMap() {
  const now = `${state.opId} ${layoutKey()}`;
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
  svg.setAttribute('aria-label', t('map'));
  readMap();
  drawPhases(phases);   // before the map is fitted: they share the height
  const onCut = state.sel?.type === 'cut';
  if (!onCut) offer = null;
  drawAreas(list, onCut, { size: size(), offer, show, choose: chooseArea });
  if (chose !== onCut) { chose = onCut; wide = onCut; view.k = 0; view.own = false; }   // all areas in view while one is chosen
  if (!view.k) fit();
  const { doc } = state;
  const href = pictured();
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
  svg.append(s('g', {}, sheetFrame(size(), toScreen, view.k, svg.getBoundingClientRect()), overlay({ toScreen, draft, cuts: onCut ? areas() : null, offer, playable: playableRing(), area, size: size(), plan, stock })));
  svg.setAttribute('class', tool ? 'adding' : drag && !drag.holds ? 'panning' : '');
  hint.textContent = said();

  const adder = name => button(t(`map.add.${name}`), () => { tool = tool === name ? null : name; update(); },
    tool === name ? 'on' : '', { 'data-key': `add-${name}` });
  refresh(tools, adder('point'), adder('zone'),
    doc.marks && button(t('map.add.mark'), () => { planning = !planning; if (tool?.kind) tool = null; update(); }, planning ? 'on' : '',
      { 'data-key': 'add-mark', 'aria-expanded': String(planning) }),
    button(t('cut'), () => update({ sel: onCut ? null : { type: 'cut' }, layers: { ...state.layers, 'Playable area': true } }),
      onCut ? 'on' : '', { 'data-key': 'edit-cut', 'aria-expanded': String(onCut) }),
    button(t(state.roads ? 'map.satellite' : 'map.roads'), () => update({ roads: !state.roads }), '', { 'data-key': 'roads', title: t(state.roads ? 'map.satellite.help' : 'map.roads.help') }),
    button('+', () => zoom(1.4), '', { 'data-key': 'zoom-in', 'aria-label': t('map.zoomIn') }),
    button('−', () => zoom(1 / 1.4), '', { 'data-key': 'zoom-out', 'aria-label': t('map.zoomOut') }),
    button(t('map.fit'), () => { wide = Boolean(doc.map.cut) && !view.own && !wide; view.k = 0; view.own = false; update(); }, '',
      { 'data-key': 'zoom-fit', title: doc.map.cut ? t('map.fit.cut') : t('map.fit.map') }));
  const covers = Boolean(tool?.kind) && svg.clientWidth < 900;   // a narrow map needs the room while a mark is placed
  drawPalette(kit, planning && Boolean(doc.marks) && !covers, tool?.kind ? tool : null, to => {
    tool = to;
    update(to ? { layers: { ...state.layers, Marks: true } } : {});
  });
}
