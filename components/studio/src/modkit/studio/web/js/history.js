// History: every change is a commit, and restoring one is a new commit, so nothing is lost.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, change, update, fail } from './store.js';
import { moment, t } from './i18n.js';

let have = {};      // {opId, list}: the last log read
let asked = null;   // the Operation and head it was read for

async function load() {
  const { opId, head } = state;
  const key = `${opId} ${head}`;
  if (asked === key) return;
  asked = key;
  try {
    const list = await api.history(opId);
    if (asked === key) { have = { opId, list }; update(); }
  } catch (error) { fail(error); }
}

function when(time) {
  const date = new Date(typeof time === 'number' ? time * 1000 : time);
  return Number.isNaN(date.getTime()) ? String(time) : moment(date);
}

function restore(sha) {
  update({ sel: null, preview: null });
  change(opId => api.restore(opId, sha));
}

export function drawHistory(el) {
  load();
  const list = have.opId === state.opId ? have.list : [];
  refresh(el, h('h2', {}, t('history')), h('table', {},
    h('tr', {}, [t('history.change'), t('history.by'), t('history.when'), ''].map(t => h('th', {}, t))),
    list.map(c => h('tr', {}, [c.message, c.author, when(c.time)].map(t => h('td', {}, t)),
      h('td', {}, c.sha === state.head ? h('span', { class: 'ok' }, t('history.current')) : button(t('history.restore'), () => restore(c.sha)))))));
}
