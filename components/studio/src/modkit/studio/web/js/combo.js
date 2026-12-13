// A unit field: it shows the unit's name; type to search the stock units, and pick with the mouse or the arrows. A name
// or an id typed in full will do as well.
import * as api from './api.js';
import { h, field, toast } from './dom.js';
import { hold } from './store.js';
import { about, card, nameOf, remember } from './units.js';

// `value` is the unit's id. `commit(id)` takes the one picked, or '' when the field was emptied; it may return false to
// refuse. `side` is whose symbols the list shows.
export function unitField(key, value, commit, { side = 'player', ...props } = {}) {
  let found = [];
  let at = -1;
  let asked = 0;
  let timer = 0;
  let picked = null;
  const list = h('ul', { hidden: true });
  const close = () => { asked += 1; clearTimeout(timer); list.hidden = true; at = -1; hold(false); };

  const take = id => (id === value ? false : commit(id));
  const input = field(key, value ? nameOf(value) : '', typed => {
    close();
    const unit = picked;
    picked = null;
    if (unit) return take(unit.id);
    if (!typed.trim()) return take('');
    named(typed.trim());
    return false;   // until the unit it names is found
  }, { autocomplete: 'off', spellcheck: 'false', ...props });
  const pick = unit => { picked = unit; input.value = unit.id; input.blur(); };

  // Typed, not picked: the one unit with that name or id.
  async function named(typed) {
    const like = u => [u.id, u.name].some(v => v?.toLowerCase() === typed.toLowerCase());
    let units;
    try { units = remember(await api.units(typed)); } catch { take(typed); return; }   // no list to look in: the checks will tell
    const hits = units.filter(like);
    const exact = hits.find(u => u.id === typed) ?? (hits.length === 1 && hits[0]);
    if (exact) take(exact.id);
    else toast(hits.length ? `${hits.length} units are called ${typed}. Pick one from the list.` : `There is no unit called ${typed}. Pick one from the list.`);
  }

  function show() {
    list.replaceChildren(...found.map((u, i) => h('li', {
      class: i === at && 'on',
      onpointerdown: e => e.preventDefault(),   // the field keeps the focus, and a finger can scroll the list
      onclick: () => pick(u),
    }, card(u), h('span', { class: 'who' }, h('b', {}, u.name || u.label || u.id), about(u.id, u, side)))));
    const opens = list.hidden && found.length;
    list.hidden = !found.length;
    hold(!list.hidden);
    if (opens) list.scrollIntoView({ block: 'nearest' });
    list.children[at]?.scrollIntoView({ block: 'nearest' });
  }

  function search() {
    clearTimeout(timer);
    asked += 1;
    const mine = asked;
    timer = setTimeout(async () => {
      const answer = await api.units(input.value.trim()).catch(() => []);
      if (mine !== asked || document.activeElement !== input) return;
      found = remember(answer);
      at = -1;
      show();
    }, 150);
  }

  input.addEventListener('input', search);
  input.addEventListener('focus', () => input.select());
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
