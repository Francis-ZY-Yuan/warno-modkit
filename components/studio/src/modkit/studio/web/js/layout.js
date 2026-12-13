// How the panels share the window. What fits is decided from the window's width; what the modder opens, closes or
// drags is remembered in this browser, separately for a wide and a narrow window.
import { $, h, button, refresh } from './dom.js';
import { state, update } from './store.js';
import { t } from './i18n.js';

const TWO_ROWS = 1400; // below: the tabs get a row of their own
const NARROW = 1100;   // below: the left panel starts as a rail
const STACK = 1000;    // below: the checks go under the flow
const DRAWER = 900;    // below: the right panel lies over the map
const KEY = 'studio.layout';

let saved = {};
try { saved = JSON.parse(localStorage.getItem(KEY)) ?? {}; } catch { /* storage blocked, or not ours */ }

function keep(name, value) {
  saved = { ...saved, [name]: value };
  try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* it still holds until a reload */ }
  update();
}

const width = () => document.documentElement.clientWidth;
const leftKey = () => (width() < NARROW ? 'leftNarrow' : 'leftWide');
const rightKey = () => (width() < DRAWER ? 'rightDrawer' : 'right');
const stripKey = () => (width() < STACK ? 'stripStacked' : 'strip');
export const isDrawer = () => width() < DRAWER;
export const leftOpen = () => saved[leftKey()] ?? width() >= NARROW;
export const rightOpen = () => saved[rightKey()] ?? !isDrawer();
export const toggleLeft = () => keep(leftKey(), !leftOpen());
export const toggleRight = () => keep(rightKey(), !rightOpen());

const limit = px => Math.round(Math.max(70, Math.min(px, $('editor').clientHeight * 0.7)));

export function applyLayout() {
  const at = document.body.classList;
  at.toggle('two-rows', width() < TWO_ROWS);
  at.toggle('narrow', width() < NARROW);
  at.toggle('stack', width() < STACK);
  at.toggle('drawer', isDrawer());
  at.toggle('left-shut', !leftOpen());
  at.toggle('right-shut', !rightOpen());
  $('grip').setAttribute('aria-label', t('layout.grip'));
  if (!state.doc) return;
  at.toggle('off-map', state.tab !== 'map');   // the phases and layers on the left are the map's
  const alone = state.doc.implementation?.kind === 'code';   // the checks have the strip to themselves: no flow
  const tall = saved[stripKey()] ?? (alone ? 120 : width() < STACK ? 200 : 148);
  document.body.style.setProperty('--strip', `${limit(tall)}px`);
  refresh($('righthead'), button(rightOpen() ? '»' : '«', toggleRight, 'bare fold', { 'data-key': 'fold-right',
    'aria-expanded': String(rightOpen()), 'aria-label': rightOpen() ? t('layout.hideRight') : t('layout.showRight'),
    title: rightOpen() ? t('layout.hideRight') : t('layout.showRight') }),
  !rightOpen() && h('span', { class: 'side' }, t('layout.right')));
}

// The bar above the flow: drag it, or use the arrow keys; a double click puts the height back.
export function setUpGrip(grip) {
  let from = null;
  const height = () => $('strip').getBoundingClientRect().height;
  grip.addEventListener('pointerdown', e => { from = { y: e.clientY, tall: height() }; grip.setPointerCapture(e.pointerId); });
  grip.addEventListener('pointermove', e => { if (from) keep(stripKey(), limit(from.tall + from.y - e.clientY)); });
  for (const end of ['pointerup', 'pointercancel']) grip.addEventListener(end, () => { from = null; });
  grip.addEventListener('dblclick', () => keep(stripKey(), undefined));
  grip.addEventListener('keydown', e => {
    const step = { ArrowUp: 16, ArrowDown: -16 }[e.key];
    if (step) { e.preventDefault(); keep(stripKey(), limit(height() + step)); }
  });
}
