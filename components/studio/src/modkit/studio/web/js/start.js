// The start screen: the Operations in the workspace, and a new one.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, fail } from './store.js';
import { openAuthoringPage } from './route.js';
import { look, nameOf } from './agent.js';

async function create(event) {
  event.preventDefault();
  const { elements } = event.target;
  elements.create.disabled = true;
  try {
    const made = await api.createOp(elements.title.value.trim(), elements.map.value);
    elements.title.value = '';
    location.hash = encodeURIComponent(made.id);
  } catch (error) { fail(error); } finally { elements.create.disabled = false; }
}

// A storyboard is the design of an Operation as a file: the authoring page is made from one.
async function imported(event) {
  const [file] = event.target.files;
  event.target.value = '';
  if (!file) return;
  let spec;
  try { spec = JSON.parse(await file.text()); } catch { fail(new Error(`${file.name} is not a storyboard: it does not read as JSON.`)); return; }
  try { location.hash = encodeURIComponent((await api.importStoryboard(spec)).id); } catch (error) { fail(error); }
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

// What an agent proposes to create: nothing is there until the modder says so.
async function answer(event, request) {
  event.target.disabled = true;
  try {
    const made = await request();
    update({ newOps: null });
    if (made.doc) location.hash = encodeURIComponent(made.id); else look();
  } catch (error) { event.target.disabled = false; fail(error); look(); }
}
const proposed = () => (state.newOps ?? []).filter(p => p.status === 'waiting').map(p => h('div', { class: 'prop', 'data-key': `new-op-${p.id}` },
  h('b', {}, `New Operation: ${p.name}`), h('div', {}, `On ${p.map}`), p.summary && h('div', {}, p.summary), h('div', { class: 'dim' }, nameOf(p.author)),
  h('div', { class: 'btns' }, button('Create it', e => answer(e, () => api.acceptOp(p.id)), 'go', { 'data-key': `accept-${p.id}` }),
    button('Discard', e => answer(e, () => api.discardOp(p.id)), '', { 'data-key': `discard-${p.id}` }))));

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
    h('section', {}, h('h2', {}, 'Operations'), proposed(),
    state.ops.length
      ? h('div', { class: 'oplist' }, state.ops.map(o => h('div', {},
        h('button', { type: 'button', class: 'open', onclick: openOp(o.id) }, sheet(docs.get(o.id)?.map.stock, 'thumb'),
          h('strong', {}, o.name), h('small', {}, told(docs.get(o.id)))),
        button('Authoring page', () => openAuthoringPage(o.id), 'bare', { 'aria-label': `Authoring page of ${o.name}`, title: 'The whole design as one page, in a new tab' }),
        button('Rename', () => renamed(o).catch(fail), 'bare', { 'aria-label': `Rename ${o.name}` }),
        button('Delete', () => deleted(o).catch(fail), 'bare', { 'aria-label': `Delete ${o.name}` }))))
      : h('p', { class: 'dim' }, 'None yet. Name your first one and pick the map it is played on, or ask your AI to propose one.')),
    h('div', { class: 'ways' }, h('form', { class: 'newop paper', onsubmit: create }, sheet(map.value, 'sheet'), h('h3', {}, 'New Operation'),
      h('label', {}, 'Name', title), h('label', {}, 'Map', map),
      h('button', { name: 'create', class: 'go', disabled: !state.maps.length }, 'Create')),
    h('div', { class: 'import' }, h('h3', {}, 'Open a storyboard'), h('p', { class: 'dim' }, 'A design somebody already has, as a storyboard.json. It becomes a new Operation.'),
      h('input', { type: 'file', id: 'storyboard', accept: '.json,application/json', hidden: true, onchange: imported }),
      button('Choose the file', () => document.getElementById('storyboard').click(), '', { 'data-key': 'import' })))));
}
