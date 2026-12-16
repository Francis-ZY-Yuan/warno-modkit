// Building and refreshing elements. Text always goes in as text nodes, never as markup: document text, unit names
// and AI replies are all data.
import { t } from './i18n.js';

const SVG = 'http://www.w3.org/2000/svg';

function fill(el, props, children) {
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (key === 'value') { el.value = value; el.defaultValue = value; }
    else el.setAttribute(key, value === true ? '' : value);
  }
  el.append(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
  return el;
}

export const h = (tag, props, ...children) => fill(document.createElement(tag), props, children);
export const s = (tag, props, ...children) => fill(document.createElementNS(SVG, tag), props, children);
export const $ = id => document.getElementById(id);

let refreshing = false;

// Replace a container's content, keeping the focused field (found again by data-key) and what is half typed in it.
export function refresh(container, ...children) {
  const old = document.activeElement;
  const key = container.contains(old) ? old.dataset?.key : null;
  const typed = key && 'defaultValue' in old && old.value !== old.defaultValue ? old.value : null;
  const caret = key && old.selectionStart !== undefined ? [old.selectionStart, old.selectionEnd] : null;
  refreshing = true;
  container.replaceChildren(...children.flat(Infinity).filter(Boolean));
  refreshing = false;
  if (!key) return;
  const now = container.querySelector(`[data-key="${CSS.escape(key)}"]`);
  if (!now) return;
  now.focus({ preventScroll: true });
  if (typed !== null) now.value = typed;
  if (caret && caret[0] !== null) now.setSelectionRange(...caret);
  if (typed !== null) now.dispatchEvent(new Event('input'));   // a unit field searches again: its list went with the old one
}

// A text field that calls `commit(value)` once, on Enter or on leaving it, and only when the value changed.
// `commit` may return false to refuse, which puts the old value back. Escape puts it back too.
export function field(key, value, commit, props = {}) {
  const { area, ...rest } = props;
  const el = h(area ? 'textarea' : 'input', { ...rest, 'data-key': key, value: value ?? '' });
  const finish = () => {
    if (refreshing || el.value === el.defaultValue) return;
    const typed = el.value;
    if (!el.checkValidity() || commit(typed) === false) el.value = el.defaultValue;
    else el.defaultValue = typed;
  };
  el.addEventListener('blur', finish);
  el.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !area && !e.isComposing) finish();
    if (e.key === 'Escape') el.value = el.defaultValue;
  });
  return el;
}

// options: values, or [value, text] pairs. A current value that is not offered is still shown.
export function choice(key, value, options, commit, props = {}) {
  const pairs = options.map(o => (Array.isArray(o) ? o : [o, o]));
  if (!pairs.some(([v]) => v === value)) pairs.unshift([value ?? '', value ? t('missing', { value }) : t('none')]);
  return h('select', { 'data-key': key, onchange: e => commit(e.target.value), ...props },
    pairs.map(([v, text]) => h('option', { value: v, selected: v === value }, text)));
}

export const button = (text, onclick, cls, props) => h('button', { type: 'button', class: cls, onclick, ...props }, text);
export const row = (name, ...value) => h('div', { class: 'row' }, h('span', {}, name), h('span', {}, ...value));

export function toast(text, good) {
  const el = h('div', { class: good ? 'toast good' : 'toast' }, text);
  $('toasts').append(el);
  setTimeout(() => el.remove(), 8000);
}
