// Comments: threads between the modder and their AI, pinned to a place in the app and kept by the server in a file. The
// right panel lists them (on the start screen, a box of its own). In comment mode their pins show, and a click drops a pin instead of doing what the element does; the tabs still work, and the map still pans and zooms.
import * as api from './api.js';
import { h, button, refresh, toast } from './dom.js';
import { state, update, fail } from './store.js';
import { copy, look, nameOf } from './agent.js';
import { fromClient, toClient } from './map.js';
import { tabs } from './route.js';
import { t } from './i18n.js';

const HERE = 'studio.comments.list';   // where the list was dragged to

const all = () => state.talk?.comments ?? [];
const missing = () => state.talk === null;   // the server has no comment routes
let box = null;        // the open note: {draft} being written or {comment} with its thread; its text field, and `edit` when that holds the comment's own text
let press = null;      // where the pointer went down
let layer, outline, pins, note, thread, list;

const tab = () => (state.doc ? state.tab : 'start');
const shownHere = c => (c.op ?? null) === (state.opId ?? null) && c.tab === tab();
const ours = el => Boolean(el?.closest?.('#comments, [data-comment-free]'));

// ---- anchors

// The shortest path that still finds the element after a redraw: from the nearest id or data-key down.
function pathOf(el) {
  const steps = [];
  for (let at = el; at && at !== document.body; at = at.parentElement) {
    const key = at.dataset?.key;
    const name = at.id ? `#${CSS.escape(at.id)}` : key ? `[data-key="${CSS.escape(key)}"]` : null;
    if (name && document.querySelectorAll(name).length === 1) { steps.unshift(name); break; }
    const alike = [...at.parentElement.children].filter(x => x.localName === at.localName);
    steps.unshift(`${at.localName}:nth-of-type(${alike.indexOf(at) + 1})`);
  }
  return steps.join(' > ');
}

const dataOf = el => el.closest('[data-ptr]')?.dataset.ptr || null;

function textOf(el) {
  const said = el.type === 'password' ? '' : el.selectedOptions?.[0]?.textContent || el.value || el.innerText || el.textContent || el.placeholder;
  // A shape on the map has its name beside it.
  const label = el.getAttribute('aria-label');
  const text = said?.trim().length === 1 && label ? label   // a button that shows a symbol
    : said || el.closest('svg g')?.querySelector('text')?.textContent || label || '';
  return Array.from(text.replace(/\s+/g, ' ').trim()).slice(0, 80).join('');
}

const onMap = el => el.closest('#map svg');

function anchorAt(el, x, y) {
  if (onMap(el)) return { map: fromClient([x, y]).map(v => Math.round(v * 10) / 10), pointer: dataOf(el) };
  const r = el.getBoundingClientRect();
  const part = (v, start, size) => (size ? Math.round((v - start) / size * 1000) / 1000 : 0);
  return { path: pathOf(el), offset: [part(x, r.left, r.width), part(y, r.top, r.height)], pointer: dataOf(el) };
}

function elementOf({ path, pointer }) {
  let el = null;
  try { el = document.querySelector(path); } catch { /* a path this browser does not read */ }
  return el && dataOf(el) === (pointer ?? null) ? el : null;   // the place may show other data by now
}

// Where a pin is in the window, or null when its place is not on screen.
function placeOf(anchor) {
  if (anchor.map) {
    const r = document.getElementById('map').getBoundingClientRect();
    const [x, y] = r.width ? toClient(anchor.map) : [-1, -1];
    return r.width && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom ? [x, y] : null;
  }
  const el = elementOf(anchor);
  const r = el?.getBoundingClientRect();
  if (!r?.width) return null;
  const x = r.left + r.width * anchor.offset[0];
  const y = r.top + r.height * anchor.offset[1];
  for (let at = el.parentElement; at; at = at.parentElement) {   // scrolled out of a panel
    if (getComputedStyle(at).overflowY === 'visible') continue;
    const c = at.getBoundingClientRect();
    if (x < c.left - 1 || x > c.right + 1 || y < c.top - 1 || y > c.bottom + 1) return null;
  }
  return [x, y];
}

// ---- the server

async function save() {
  const text = box.field.value.trim();
  if (!text) { toast(t('comments.empty')); return; }
  const mine = box;
  const { comment, draft, edit } = mine;
  try {
    const done = draft ? await api.addComment({ ...draft, text }) : edit ? await api.changeComment(comment.id, { text }) : await api.replyTo(comment.id, text);
    put(done);
    if (box !== mine) return;
    if (draft) closeBox();
    else openBox({ comment: done });
  } catch (error) {   // the note stays open, with what was typed
    if ([404, 405].includes(error.status) && !edit && (draft || all().some(c => c.id === comment.id))) toast(t('comments.old')); else fail(error);
  }
}

const keep = comments => update({ talk: { ...state.talk, comments } });

function put(done) {
  const i = all().findIndex(c => c.id === done.id);
  keep(i < 0 ? [...all(), done] : all().with(i, done));
}

async function setStatus(c) {
  try { put(await api.changeComment(c.id, { status: c.status === 'open' ? 'resolved' : 'open' })); } catch (error) { fail(error); }
}

async function remove(c) {
  if (!confirm(t('comments.delete.ask', { n: c.n }))) return;
  try {
    await api.deleteComment(c.id);
    if (box?.comment?.id === c.id) closeBox();
    keep(all().filter(x => x.id !== c.id));
  } catch (error) { fail(error); }
}

// ---- the note box

const byAi = r => r.author.startsWith('ai:');
const answered = c => Boolean(c.replies?.length) && byAi(c.replies.at(-1));
// All it said since the modder's last word: a second reply does not hide the first.
const answers = c => c.replies.slice(c.replies.findLastIndex(r => !byAi(r)) + 1);
const tabName = c => tabs()[c.tab] ?? '';
// The answers in `now` that `had` does not hold, as lines to announce.
export const newAnswers = (had, now) => now.filter(c => (c.op ?? null) === (state.opId ?? null))
  .filter(c => answered(c) && had.some(x => x.id === c.id && (x.replies ?? []).length < c.replies.length))
  .map(c => t('comments.come', { n: String(c.n), page: tabName(c) }));

function drawThread() {
  const { comment: c } = box;
  const said = (author, text) => h('div', { class: author === 'you' ? 'said' : 'said ai' }, h('b', {}, nameOf(author)), h('p', {}, text));
  refresh(thread, !box.edit && said('you', c.text), (c.replies ?? []).map(r => said(r.author, r.text)));
}

function openBox(what) {
  const { comment: c, draft, edit } = what;
  const field = h('textarea', { 'aria-label': c && !edit ? t('comments.reply') : t('bar.comment'), placeholder: c && !edit ? t('comments.reply.help') : t('comments.write.help'),
    value: edit ? c.text : '',
    onkeydown: e => {
      e.stopPropagation();
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); save(); }
      if (e.key === 'Escape') closeBox();
    } });
  box = { ...what, field };
  const about = (c ?? draft).element_text;
  if (c) drawThread();
  note.replaceChildren(h('div', { class: 'top' }, h('b', {}, c ? t('comments.n', { n: c.n }) : t('comments.new')), button('✕', closeBox, 'bare', { 'aria-label': t('comments.close') })),
    about ? h('div', { class: 'dim about' }, about) : '', ...(c ? [thread] : []), field,
    h('div', { class: 'btns' }, button(c && !edit ? t('comments.reply') : t('save'), save, 'go'),
      ...(edit ? [button(t('cancel'), () => openBox({ comment: box.comment }))] : c ? [
        button(c.status === 'open' ? t('comments.resolve') : t('comments.reopen'), () => { const now = box.comment; closeBox(); setStatus(now); }),
        button(t('edit'), () => openBox({ comment: box.comment, edit: true }), 'bare'), button(t('delete'), () => remove(box.comment), 'bare')] : [button(t('cancel'), closeBox)])));
  note.hidden = false;
  thread.scrollTop = thread.scrollHeight;
  place();
  update();   // draws the new pin
  field.focus();
}

function closeBox() {
  box = null;
  note.hidden = true;
  update();
}

function dropPin(x, y) {
  const el = document.elementsFromPoint(x, y).find(e => !ours(e));
  if (!el || el === document.documentElement || el === document.body) return;
  if (missing()) { toast(t('comments.old')); return; }
  openBox({ draft: { tab: tab(), op: state.opId, head: state.head, anchor: anchorAt(el, x, y), element_text: textOf(el),
    viewport: [innerWidth, innerHeight] } });
}

// ---- drawing

// Pins and the note box are put where their anchors are now: after every redraw, scroll and resize.
function place() {
  if (!state.commenting) return;
  for (const pin of pins.children) {
    const at = placeOf(pin.anchor);
    pin.hidden = !at;
    if (at) {
      pin.style.translate = `${at[0]}px ${at[1]}px`;
      pin.classList.toggle('flip', at[0] > innerWidth - 220);
    }
  }
  if (!box) return;
  const at = placeOf((box.comment ?? box.draft).anchor) ?? [innerWidth / 2, innerHeight / 3];
  const { offsetWidth: w, offsetHeight: t } = note;
  note.style.left = `${Math.max(8, Math.min(at[0] + 14, innerWidth - w - 8))}px`;
  note.style.top = `${Math.max(8, Math.min(at[1] + 14, innerHeight - t - 8))}px`;
}

function pinOf(c, n) {
  const el = h('div', { class: `pin ${c.status ?? 'draft'}` },
    h('button', { type: 'button', 'aria-label': c.id && answered(c) ? t('comments.answered', { n: String(n) }) : t('comments.n', { n: String(n) }), class: c.id && answered(c) ? 'answered' : null, onclick: () => { if (c.id) openBox({ comment: c }); } }, String(n)),
    c.text && h('span', {}, c.id && answered(c) ? answers(c).map(r => r.text).join('\n\n') : c.text));
  el.anchor = c.anchor;
  return el;
}

function show(c) {
  if (!state.commenting) update({ commenting: true });
  if (c.anchor.map) {
    if (!placeOf(c.anchor)) toast(t('comments.outside'));
  } else {
    const el = elementOf(c.anchor);
    if (el) el.scrollIntoView({ block: 'center', inline: 'nearest' });
    else toast(t('comments.gone'));
  }
  openBox({ comment: c });
}

function drawList(el, floating) {
  const file = state.talk?.file;
  const mine = all().filter(c => (c.op ?? null) === (state.opId ?? null));
  const here = mine.filter(shownHere);
  const others = Object.entries(tabs()).map(([id, name]) => [id, name, mine.filter(c => c.tab === id && id !== tab()).length]).filter(x => x[2]);
  const open = here.filter(c => c.status === 'open').length;
  refresh(el,
    h(floating ? 'div' : 'h5', { class: 'grab' }, floating ? h('b', {}, t('comments')) : t('comments'), open > 0 && h('span', { class: 'count' }, String(open)),
      floating && button('✕', toggle, 'bare', { 'aria-label': t('comments.leave') })),
    missing() ? h('p', { class: 'bad' }, t('comments.old')) : [
      h('div', { class: 'all' }, here.length
        ? here.map(c => h('button', { type: 'button', class: `one ${c.status}`, 'data-key': `comment-${c.id}`, onclick: () => show(c) },
          h('i', {}, String(c.n)), h('span', {}, c.text,
            answered(c) ? answers(c).map(r => h('small', { class: 'answer' }, `${nameOf(r.author)}: ${r.text}`)) : c.element_text && h('small', {}, c.element_text))))
        : h('p', { class: 'dim' }, state.commenting ? t('comments.click')
          : t('comments.press'))),
      others.length > 0 && h('div', { class: 'else' }, others.map(([id, name, count]) =>
        button(`${name}: ${count}`, () => { closeBox(); update({ tab: id }); }, 'bare'))),
      file && h('div', { class: 'file' }, h('span', { class: 'dim', title: file }, file), button(t('comments.copyPath'), () => copy(file, t('copied.path')), 'bare'))]);
}

export const drawTalk = el => drawList(el, false);

export function drawComments() {
  if (!layer) setUp();
  document.body.classList.toggle('commenting', Boolean(state.commenting));
  layer.hidden = !state.commenting;
  if (!state.commenting) return;
  outline.hidden = true;
  const about = box?.comment ?? box?.draft;
  if (about && !((about.op ?? null) === (state.opId ?? null) && about.tab === tab())) closeBox();
  pins.replaceChildren(...all().filter(shownHere).map(c => pinOf(c, c.n)), ...(box?.draft ? [pinOf(box.draft, '+')] : []));
  list.hidden = Boolean(state.doc);
  if (!state.doc) drawList(list, true);
  if (box?.comment) {
    const now = all().find(c => c.id === box.comment.id);
    if (!now) closeBox(); else { box.comment = now; drawThread(); }
  }
  place();
}

// ---- the mode

export function toggle() {
  if (state.commenting && box?.field.value.trim() && box.draft && !confirm(t('comments.leave.ask'))) return;
  if (box) closeBox();
  update({ commenting: !state.commenting });
  if (state.commenting) look();
}

const stop = e => { e.preventDefault(); e.stopPropagation(); };

// The map gets its pointer events, so that it pans; it takes hold of nothing while comments are on.
function swallow(e) {
  if (!state.commenting || ours(e.target) || document.querySelector('dialog[open]')) return;
  if (e.type === 'pointerdown') press = e.button === 0 ? [e.clientX, e.clientY] : null;
  if (e.type === 'pointerup' && press) {
    const still = Math.hypot(e.clientX - press[0], e.clientY - press[1]) < 4;
    press = null;
    if (still) dropPin(e.clientX, e.clientY);
  }
  if (e.type.startsWith('pointer') && e.target.closest?.('#map svg')) return;
  stop(e);
}

function hover(e) {
  if (!state.commenting) return;
  const el = press || ours(e.target) || document.querySelector('dialog[open]') ? null : e.target;
  outline.hidden = !el || el === document.documentElement || el === document.body || (onMap(el) && !dataOf(el));
  if (outline.hidden) return;
  const r = el.getBoundingClientRect();
  Object.assign(outline.style, { left: `${r.left - 2}px`, top: `${r.top - 2}px`, width: `${r.width + 4}px`, height: `${r.height + 4}px` });
}

function keys(e) {
  if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog[open], :popover-open')) return;
  if (e.target.closest?.('input, textarea, select')) return;
  if (e.key === 'c') { e.preventDefault(); toggle(); }
  else if (e.key === 'Escape' && state.commenting) { if (box) closeBox(); else toggle(); }
}

function dragList() {
  let from = null;
  const put = ([x, y]) => {
    list.style.left = `${Math.max(0, Math.min(x, innerWidth - 120))}px`;
    list.style.top = `${Math.max(0, Math.min(y, innerHeight - 60))}px`;
    list.style.right = 'auto';
  };
  try { const at = JSON.parse(localStorage.getItem(HERE)); if (at) put(at); } catch { /* the usual place */ }
  list.addEventListener('pointerdown', e => {
    if (!e.target.closest('.grab') || e.target.closest('button')) return;
    const r = list.getBoundingClientRect();
    from = [e.clientX - r.left, e.clientY - r.top];
    list.setPointerCapture(e.pointerId);
  });
  list.addEventListener('pointermove', e => { if (from) put([e.clientX - from[0], e.clientY - from[1]]); });
  list.addEventListener('pointerup', () => {
    if (!from) return;
    from = null;
    const r = list.getBoundingClientRect();
    try { localStorage.setItem(HERE, JSON.stringify([r.left, r.top])); } catch { /* it holds until a reload */ }
  });
}

function setUp() {
  outline = h('div', { class: 'outline', hidden: true });
  pins = h('div');
  note = h('div', { class: 'note', hidden: true });
  thread = h('div', { class: 'thread' });
  list = h('div', { class: 'list' });
  layer = h('div', { id: 'comments' }, outline, pins, list, note);
  document.body.append(layer);
  dragList();
  for (const type of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'dblclick']) document.addEventListener(type, swallow, true);
  document.addEventListener('pointermove', hover, true);
  document.addEventListener('scroll', place, true);
  addEventListener('keydown', keys);
}
