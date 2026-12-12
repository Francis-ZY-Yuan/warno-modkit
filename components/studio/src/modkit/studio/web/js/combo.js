// A unit field: type to search the stock unit list, pick with the mouse or the arrows, or type a name in full.
import * as api from './api.js';
import { h, field } from './dom.js';

export function unitField(key, value, commit, props = {}) {
  let found = [];
  let at = -1;
  let asked = 0;
  let timer = 0;
  const list = h('ul', { hidden: true });
  const close = () => { asked += 1; clearTimeout(timer); list.hidden = true; at = -1; };
  const input = field(key, value, typed => { close(); return commit(typed.trim()); },
    { autocomplete: 'off', spellcheck: 'false', ...props });
  const pick = unit => { input.value = unit.id; input.blur(); };

  function show() {
    list.replaceChildren(...found.map((u, i) => h('li', {
      class: i === at && 'on',
      onpointerdown: e => { e.preventDefault(); pick(u); },
    }, u.label || u.id, u.label && u.label !== u.id && h('small', {}, u.id))));
    list.hidden = !found.length;
    list.children[at]?.scrollIntoView({ block: 'nearest' });
  }

  function search() {
    clearTimeout(timer);
    asked += 1;
    const mine = asked;
    timer = setTimeout(async () => {
      const answer = await api.units(input.value.trim()).catch(() => []);
      if (mine !== asked || document.activeElement !== input) return;
      found = answer;
      at = -1;
      show();
    }, 150);
  }

  input.addEventListener('input', search);
  input.addEventListener('blur', close);
  // Capture: the arrows and Enter act on the open list before the field commits what is typed.
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (list.hidden) { search(); return; }
      at = e.key === 'ArrowDown' ? (at + 1) % found.length : (at <= 0 ? found.length : at) - 1;
      show();
    } else if (e.key === 'Enter' && !list.hidden && found[at]) {
      e.stopImmediatePropagation();
      pick(found[at]);
    } else if (e.key === 'Escape') close();
  }, true);
  return h('div', { class: 'combo' }, input, list);
}
