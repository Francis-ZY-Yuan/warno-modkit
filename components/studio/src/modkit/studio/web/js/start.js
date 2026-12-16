// The start screen: the Operations in the workspace, a new one, and a copy of one of the toolkit's worked examples.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, fail } from './store.js';
import { openAuthoringPage } from './route.js';
import { look, nameOf } from './agent.js';
import { t, told } from './i18n.js';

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
  try { spec = JSON.parse(await file.text()); } catch { fail(new Error(t('start.notJson', { file: file.name }))); return; }
  try { location.hash = encodeURIComponent((await api.importStoryboard(spec)).id); } catch (error) { fail(error); }
}

// A worked example opens as a copy in the workspace; its code is agreed to before the first build, as any code is.
async function copied(event, example) {
  event.target.disabled = true;
  try {
    const made = await api.copyExample(example.id);
    update({ ops: await api.ops() });
    location.hash = encodeURIComponent(made.id);
  } catch (error) { event.target.disabled = false; fail(error); }
}

async function renamed(o) {
  const name = prompt(t('start.rename.ask', { name: o.name }), o.name)?.trim();
  if (!name || name === o.name) return;
  try { await api.renameOp(o.id, name); } catch (error) { fail(error); }
  update({ ops: await api.ops() });
}

async function deleted(o) {
  if (!confirm(t('start.delete.ask', { name: o.name }))) return;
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

const summed = doc => (doc ? (doc.game_build ? t('start.built', { map: doc.map.stock, build: String(doc.game_build) }) : t('start.unbuilt', { map: doc.map.stock })) : '');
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
  h('b', {}, t(p.example ? 'start.proposedExample' : 'start.proposed', { name: p.name })), h('div', {}, t('start.on', { map: p.map })), p.summary && h('div', {}, p.summary), h('div', { class: 'dim' }, nameOf(p.author)),
  h('div', { class: 'btns' }, button(t('start.createIt'), e => answer(e, () => api.acceptOp(p.id)), 'go', { 'data-key': `accept-${p.id}` }),
    button(t('discard'), e => answer(e, () => api.discardOp(p.id)), '', { 'data-key': `discard-${p.id}` }))));

export function drawStart(el) {
  if (state.opId) { refresh(el, h('div', {}, h('p', { class: 'dim' }, t('start.opening')))); return; }
  read(state.ops);
  const before = el.querySelector('form')?.elements;
  const title = h('input', { name: 'title', 'data-key': 'new-name', required: true, pattern: '.*\\S.*', autocomplete: 'off' });
  const map = h('select', { name: 'map', 'data-key': 'new-map', required: true, onchange: () => update() }, state.maps.map(m => h('option', { value: m.id }, m.id)));
  if (before) {
    title.value = before.title.value;
    if (before.map.value) map.value = before.map.value;
  }
  refresh(el, h('div', {},
    state.status && !state.status.configured && h('p', { class: 'notice' }, told(state.status.message) || t('start.noGame')),
    // The Operations and the examples share the wide column; the ways to a new one keep the narrow one.
    h('div', { class: 'lists' }, h('section', {}, h('h2', {}, t('operations')), proposed(),
    state.ops.length
      ? h('div', { class: 'oplist' }, state.ops.map(o => h('div', {},
        h('button', { type: 'button', class: 'open', onclick: openOp(o.id) }, sheet(docs.get(o.id)?.map.stock, 'thumb'),
          h('strong', {}, o.name), h('small', {}, summed(docs.get(o.id)))),
        button(t('authoring'), () => openAuthoringPage(o.id), 'bare', { 'aria-label': t('start.authoring', { name: o.name }), title: t('start.authoring.help') }),
        button(t('rename'), () => renamed(o).catch(fail), 'bare', { 'aria-label': t('start.rename', { name: o.name }) }),
        button(t('delete'), () => deleted(o).catch(fail), 'bare', { 'aria-label': t('start.delete', { name: o.name }) }))))
      : h('p', { class: 'dim' }, t('start.none'))),
    state.examples?.length > 0 && h('section', { class: 'examples' }, h('h2', {}, t('start.examples')), h('p', { class: 'dim' }, t('start.examples.help')),
      h('div', { class: 'oplist' }, state.examples.map(e => h('div', { 'data-key': `example-${e.id}` },
        h('div', { class: 'open' }, sheet(e.map, 'thumb'), h('strong', {}, e.name), h('small', {}, e.summary)),
        button(t('start.copy'), event => copied(event, e), '', { 'data-key': `copy-${e.id}`, 'aria-label': t('start.copy.label', { name: e.name }) })))))),
    h('div', { class: 'ways' }, h('form', { class: 'newop paper', onsubmit: create }, sheet(map.value, 'sheet'), h('h3', {}, t('start.new')),
      h('label', {}, t('name'), title), h('label', {}, t('map'), map),
      h('button', { name: 'create', class: 'go', disabled: !state.maps.length }, t('start.create'))),
    h('div', { class: 'import' }, h('h3', {}, t('start.open')), h('p', { class: 'dim' }, t('start.open.help')),
      h('input', { type: 'file', id: 'storyboard', accept: '.json,application/json', hidden: true, onchange: imported }),
      button(t('start.choose'), () => document.getElementById('storyboard').click(), '', { 'data-key': 'import' })))));
}
