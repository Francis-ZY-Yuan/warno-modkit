// A unit field: it shows the unit's name and opens the chooser (chooser.js) under it. A click, Enter, Space or an arrow
// opens it; typing opens it on what was typed.
import { h } from './dom.js';
import { choose, isOpenFor } from './chooser.js';
import { nameOf } from './units.js';
import { t } from './i18n.js';

// `value` is the unit's id. `commit(id)` takes the one picked, or '' for none, which a field with a placeholder allows.
// `side` is the Operation's side the unit is for: its units are offered first, under its symbol. `carries`, for a
// transport, is the unit it carries.
export function unitField(key, value, commit, { side = 'player', carries, placeholder, ...props } = {}) {
  let wasOpen = false;
  const show = typed => choose(el, { value, side, clear: placeholder !== undefined, carriedBy: carries, pick: id => { if (id !== (value ?? '')) commit(id); } }, typed);
  const name = value ? nameOf(value) : '';
  const says = props['aria-label'];
  const el = h('button', { type: 'button', class: value ? 'unitpick' : 'unitpick empty', ...props, 'aria-label': says && (name ? t('edit.value', { what: says, value: name }) : says),
    'data-key': key, 'aria-haspopup': 'dialog', 'aria-expanded': 'false',
    onpointerdown: () => { wasOpen = isOpenFor(el); },   // this press closes it, so its click must not open it again
    onclick: () => { if (!wasOpen) show(); wasOpen = false; },
    onkeydown: e => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); show(); }
      else if (e.key.length === 1 && e.key !== ' ') { e.preventDefault(); show(e.key); }
    } }, h('span', {}, name || placeholder || t('combo.choose')));
  return h('div', { class: 'combo' }, el);
}
