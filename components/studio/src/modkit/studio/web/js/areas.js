// The list of the areas a map can be played on: the playable area is chosen here, or by a click on the map, and never
// drawn by hand.
import { h, button, field, refresh } from './dom.js';
import { state, update } from './store.js';
import { cutsNow, placed, sameBox, sized, wholeArea } from './boxes.js';
import { language, t } from './i18n.js';
import { pictureUrl } from './api.js';

const MORE = 60;   // rows at a time: some maps have hundreds


let least = [0, 0];      // the smallest width and height to show, px
let shown = MORE;
let made = null;         // what the rows on screen were made from
let filling = false;     // the rows are being replaced: the focus they get back is not the modder's doing
let head, rows;

// The areas in the list, the largest first; on the map a click takes one of the same.
export const areas = () => (cutsNow() ?? []).filter(([x0, y0, x1, y1]) => x1 - x0 >= least[0] - 0.5 && y1 - y0 >= least[1] - 0.5);

function where([x0, y0, x1, y1]) {
  const [left, top, right, bottom] = wholeArea();
  const third = (v, from, to) => Math.min(2, Math.max(0, Math.floor(3 * (v - from) / (to - from))));
  return t(`areas.where.${third((y0 + y1) / 2, top, bottom)}${third((x0 + x1) / 2, left, right)}`);   // row and column
}

function thumb(box, size) {
  const part = (v, i) => `${100 * v / size[i % 2]}%`;
  return h('span', { class: 'spot', style: `aspect-ratio:${size[0]}/${size[1]}` },
    h('span', { class: 'ground', style: `background-image:url("${pictureUrl(state.doc.map.stock)}")` }),
    box && h('i', { style: `left:${part(box[0], 0)};top:${part(box[1], 1)};width:${part(box[2] - box[0], 0)};height:${part(box[3] - box[1], 1)}` }));
}

// `el` shows the list, or nothing when `open` is false. `offer` is the area outlined on the map; `show(box)` outlines
// another, and `choose(box)` takes one, null for the whole map.
export function drawAreas(el, open, { size, offer, show, choose }) {
  el.hidden = !open;
  if (!open) { made = null; shown = MORE; return; }
  if (!head) {
    head = h('div', { class: 'areahead' });
    rows = h('div', { class: 'arearows', onkeydown: step });
    el.append(head, rows);
  }
  const { cut, stock, layout } = state.doc.map;
  const list = areas();
  const at = list.findIndex(box => sameBox(box, cut));
  const key = JSON.stringify([language(), state.opId, stock, layout, cut, least, Boolean(cutsNow()), list.length]);
  const fresh = made?.key !== key;
  const need = Math.max(at, offer ? list.indexOf(offer) : -1) + 1;
  if (need > shown) shown = Math.ceil(need / MORE) * MORE;
  if (fresh || made.shown !== shown) {
    const first = !made;
    made = { key, shown };
    const limit = i => field(`area-least-${i}`, String(least[i]), v => { least = least.with(i, Number(v)); shown = MORE; update(); },
      { type: 'number', required: true, min: 0, step: 10, 'aria-label': i ? t('areas.height') : t('areas.width') });
    refresh(head, h('h5', {}, t('cut')), h('p', { class: 'dim' }, t('areas.why')),
      h('div', { class: 'least' }, t('areas.least'), limit(0), '×', limit(1), 'px'));
    const row = (box, name, place) => h('button', { type: 'button', class: 'area', 'data-key': `area-${box?.join() ?? 'whole'}`,
      'aria-pressed': String(box ? sameBox(box, cut) : !cut), onclick: () => choose(box),
      onpointerenter: e => { if (e.pointerType === 'mouse') show(box); }, onpointerleave: () => show(null),
      onfocus: () => filling || show(box), onblur: () => filling || show(null) },
    thumb(box, size), h('span', {}, h('b', {}, name), h('small', {}, place)));
    filling = true;
    refresh(rows, row(null, t('wholeMap'), sized(wholeArea())),
      !cutsNow() ? h('p', { class: 'dim' }, t('areas.reading'))
        : !list.length && h('p', { class: 'dim' }, cutsNow().length ? t('areas.tooLarge') : t('areas.none')),
      list.slice(0, shown).map(box => row(box, sized(box), t('areas.from', { where: where(box), at: placed(box) }))),
      list.length > shown && button(t('areas.more', { n: list.length - shown }), () => { shown += MORE; update(); }, '', { 'data-key': 'area-more' }));
    filling = false;
    if (fresh || first) rows.querySelector('[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' });
  }
  const on = offer && `area-${offer.join()}`;
  for (const el of rows.querySelectorAll('.area')) el.classList.toggle('lit', el.dataset.key === on);
}

// The row of an area the pointer is over on the map.
export const reveal = box => rows?.querySelector(`[data-key="${CSS.escape(`area-${box.join()}`)}"]`)?.scrollIntoView({ block: 'nearest' });

function step(e) {
  const to = { ArrowDown: 'nextElementSibling', ArrowUp: 'previousElementSibling' }[e.key];
  const next = to && e.target.closest('button')?.[to];
  if (!next) return;
  e.preventDefault();
  next.focus();
}
