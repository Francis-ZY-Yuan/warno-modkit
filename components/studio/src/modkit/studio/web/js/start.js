// The start screen: the Operations in the workspace, and a new one.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { forgetChat } from './chats.js';
import { state, update, fail } from './store.js';

async function create(event) {
  event.preventDefault();
  const { elements } = event.target;
  elements.create.disabled = true;
  try {
    const made = await api.createOp(elements.title.value.trim(), elements.map.value);
    forgetChat(made.id);   // an earlier Operation may have had this id
    elements.title.value = '';
    location.hash = encodeURIComponent(made.id);
  } catch (error) { fail(error); } finally { elements.create.disabled = false; }
}

async function renamed(o) {
  const name = prompt(`A new name for ${o.name}`, o.name)?.trim();
  if (!name || name === o.name) return;
  try { await api.renameOp(o.id, name); } catch (error) { fail(error); }
  update({ ops: await api.ops() });
}

async function deleted(o) {
  if (!confirm(`Delete ${o.name}? Its folder, history included, moves to .deleted in the workspace folder.`)) return;
  try {
    await api.deleteOp(o.id);
    forgetChat(o.id);
  } catch (error) { fail(error); }
  update({ ops: await api.ops() });
}

// What the list says about each Operation is in its document: read once for every new list.
let docs = new Map();
let readFor = null;
async function read(ops) {
  if (readFor === ops) return;
  readFor = ops;
  const found = await Promise.all(ops.map(o => api.getOp(o.id).then(got => [o.id, got.doc], () => null)));
  if (readFor !== ops) return;
  docs = new Map(found.filter(Boolean));
  update();
}

const told = doc => (doc ? `${doc.map.stock}, ${doc.game_build ? `built on ${doc.game_build}` : 'not built yet'}` : '');
const sheet = (map, cls) => h('img', { class: cls, src: map && api.pictureUrl(map), alt: '' });
const openOp = id => () => { location.hash = encodeURIComponent(id); };

export function drawStart(el) {
  if (state.opId) { refresh(el, h('div', {}, h('p', { class: 'dim' }, 'Opening…'))); return; }
  read(state.ops);
  const before = el.querySelector('form')?.elements;
  const title = h('input', { name: 'title', 'data-key': 'new-name', required: true, pattern: '.*\\S.*', autocomplete: 'off' });
  const map = h('select', { name: 'map', 'data-key': 'new-map', required: true, onchange: () => update() }, state.maps.map(m => h('option', { value: m.id }, m.id)));
  if (before) {
    title.value = before.title.value;
    if (before.map.value) map.value = before.map.value;
  }
  refresh(el, h('div', {},
    state.status && !state.status.configured && h('p', { class: 'notice' }, state.status.message || 'The game folder is not set up yet.'),
    h('section', {}, h('h2', {}, 'Operations'),
    state.ops.length
      ? h('div', { class: 'oplist' }, state.ops.map(o => h('div', {},
        h('button', { type: 'button', class: 'open', onclick: openOp(o.id) }, sheet(docs.get(o.id)?.map.stock, 'thumb'),
          h('strong', {}, o.name), h('small', {}, told(docs.get(o.id)))),
        button('Rename', () => renamed(o).catch(fail), 'bare', { 'aria-label': `Rename ${o.name}` }),
        button('Delete', () => deleted(o).catch(fail), 'bare', { 'aria-label': `Delete ${o.name}` }))))
      : h('p', { class: 'dim' }, 'None yet. Name your first one and pick the map it is played on.')),
    h('form', { class: 'newop paper', onsubmit: create }, sheet(map.value, 'sheet'), h('h3', {}, 'New Operation'),
      h('label', {}, 'Name', title), h('label', {}, 'Map', map),
      h('button', { name: 'create', class: 'go', disabled: !state.maps.length }, 'Create'))));
}
