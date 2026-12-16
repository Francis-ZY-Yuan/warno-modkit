// The parts the design's pages are made of: a field bound to one place in the document, a list of sentences, and rows
// that are added, moved and removed. Every change is a patch, as everywhere.
import { h, button, field } from './dom.js';
import { edit } from './store.js';
import { put, pointer } from './patch.js';
import { t } from './i18n.js';

// Enter leaves a field of one sentence, which saves it; Shift+Enter still breaks the line.
export function leaving(el) {
  el.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); el.blur(); } });
  return el;
}

export const at = (doc, path) => path.reduce((node, key) => node?.[key], doc);
const short = text => (text.length > 60 ? `${text.slice(0, 57)}…` : text);

// A row is found by its number, so each edit makes sure it is still the one that was on the screen: `was` is the row as
// it was drawn, told apart by its id, name, title or unit, or for a sentence and a list by all of it.
const mark = row => (row !== null && typeof row === 'object' ? row.id ?? row.name ?? row.title ?? row.unit ?? JSON.stringify(row) : row);
export const still = (doc, path, was) => at(doc, path) !== undefined && mark(at(doc, path)) === mark(was);

// Set the member that `path` ends in. `row` is the list row it belongs to, when it belongs to one.
export const set = (path, value, what, row) => edit(what, doc => {
  const node = path.slice(0, -1);
  return row && !still(doc, node, row) ? null : [put(at(doc, node), path.at(-1), value, ...node)];
});

// A text at `path`. `what` says in the history what it is: "Phase 1, deadline". `refuse` may turn a value down.
export function words(path, value, what, { row, refuse, ...props } = {}) {
  return leaving(field(path.join('/'), value, typed => {
    const now = typed.trim();
    if (refuse?.(now)) return false;
    set(path, now, now ? t('edit.value', { what, value: short(now) }) : t('edit.cleared', { what }), row);
    return true;
  }, { area: true, rows: 1, 'data-ptr': pointer(...path), 'aria-label': what, ...props }));
}

export const add = (path, value, what) => edit(what, () => [{ op: 'add', path: pointer(...path, '-'), value }]);

export const remove = (path, row, what) => button('✕', () => edit(t('remove.what', { what }), doc =>
  (still(doc, path, row) ? [{ op: 'remove', path: pointer(...path) }] : null)), 'bare', { 'aria-label': t('remove.what', { what }), title: t('remove') });

// The patch that takes row `i` of a list to place `to`; null when the rows are no longer those that were on the screen.
export const moved = (doc, list, i, to, rows) => (!still(doc, [...list, i], rows[i]) || !still(doc, [...list, to], rows[to]) ? null
  : [{ op: 'remove', path: pointer(...list, i) }, { op: 'add', path: pointer(...list, to), value: at(doc, [...list, i]) }]);

// Up and down as two buttons: they work by touch and by key, where a drag does not.
export function movers(list, i, rows, what) {
  const twins = rows.slice(0, i).filter(row => mark(row) === mark(rows[i])).length;   // the same unit may have two rows
  const move = (to, text, way) => button(text, () => edit(t(`move.${way}.what`, { what }), doc => moved(doc, list, i, to, rows)), 'bare', { disabled: to < 0 || to >= rows.length, 'data-key': `${list.join('/')}/${mark(rows[i])}/${twins}/${way}`,
    'aria-label': t(`move.${way}.what`, { what }), title: t(`move.${way}`) });
  return [move(i - 1, '↑', 'up'), move(i + 1, '↓', 'down')];
}

// A list of sentences: each can be rewritten, emptying one removes it, and Enter in the last field adds one.
export function sentences(path, list, what, placeholder) {
  return h('div', { class: 'sentences', 'data-ptr': pointer(...path) },
    list.length > 0 && h('ul', {}, list.map((text, i) => h('li', {},
      leaving(field(`${path.join('/')}/${i}`, text, typed => {
        const now = typed.trim();
        edit(now ? t('edit.change', { what, value: short(now) }) : t('edit.removed', { what, value: short(text) }), doc => (!still(doc, [...path, i], text) ? null
          : [now ? { op: 'replace', path: pointer(...path, i), value: now } : { op: 'remove', path: pointer(...path, i) }]));
        return true;
      }, { area: true, rows: 1, 'aria-label': t('sentence.n', { what, number: i + 1 }) })),
      remove([...path, i], text, t('edit.value', { what, value: short(text) }))))),
    adder(`${path.join('/')}/add`, placeholder, text => add(path, text, t('edit.added', { what, value: short(text) }))));
}

// The dashed field under a list: what is typed in it becomes a new row.
export const adder = (key, placeholder, make) => h('div', { class: 'add' }, field(key, '', typed => {
  if (!typed.trim()) return false;
  make(typed.trim());
  return true;
}, { placeholder, 'aria-label': placeholder }));

// The first id of the form <stem><n> that no row has.
export function nextId(rows, stem = '', from = 1) {
  const taken = new Set(rows.map(r => r.id));
  let n = from;
  while (taken.has(`${stem}${n}`)) n += 1;
  return `${stem}${n}`;
}
