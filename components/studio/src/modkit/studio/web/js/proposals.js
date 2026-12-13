// Proposals: changes an agent asks for. They change nothing until the modder applies one.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, change, fail } from './store.js';
import { look, nameOf } from './agent.js';
import { applied } from './patch.js';
import { isAdvice } from './checks.js';
import { t, told } from './i18n.js';


const KEPT = 3;   // settled cards that stay in sight

const settled = () => state.settled.map(p => p.id);
export const waiting = () => (state.waiting ?? []).filter(p => !settled().includes(p.id));

const settle = (p, outcome) => update({
  settled: [{ ...p, outcome }, ...state.settled.filter(x => x.id !== p.id)].slice(0, KEPT),
  preview: state.preview?.id === p.id ? null : state.preview,
});
const unsettle = p => update({ settled: state.settled.filter(x => x.id !== p.id) });

function apply(p) {
  settle(p, t('proposals.applying'));
  let gone = false;   // applied or discarded in another tab, or the studio was restarted since
  change(opId => api.applyProposal(opId, p.id).catch(error => { gone = error.status === 404; throw error; }))
    .then(ok => { if (ok) settle(p, t('proposals.applied')); else if (gone) settle(p, t('proposals.gone')); else unsettle(p); look(); });
}

async function discard(p) {
  try {
    await api.discardProposal(state.opId, p.id).catch(error => { if (error.status !== 404) throw error; });
    settle(p, t('proposals.discarded'));
  } catch (error) { fail(error); }
}

function show({ id, patch }) {
  if (state.preview?.id === id) { update({ preview: null }); return; }
  try {
    update({ preview: { id, doc: applied(state.doc, patch) }, tab: 'map' });
  } catch {
    fail(new Error(t('proposals.unfit')));
  }
}

function verdict(checks) {
  if (!checks) return h('span', { class: 'dim' }, t('proposals.notRun'));
  const bad = checks.filter(c => !c.ok && !isAdvice(c));
  return bad.length
    ? [h('span', { class: 'bad' }, t('proposals.fail', { n: bad.length })), h('div', { class: 'fails', tabindex: '0' }, bad.map(c => h('div', {}, told(c.message))))]
    : h('span', { class: 'ok' }, t('proposals.pass'));
}

// The files of the Operation's code that it would write, each whole.
const opened = new Set();
const files = p => p.files?.length > 0 && [p.files.map(f => {
  const key = `${p.id} ${f.path}`;
  return h('details', { open: opened.has(key), ontoggle: e => (e.target.open ? opened.add(key) : opened.delete(key)) },
    h('summary', { 'data-key': `file-${key}` }, t('edit.value', { what: f.path, value: f.text === null ? t('file.deleted') : f.before === null ? t('file.new') : t('file.changed') })), h('pre', {}, f.text ?? f.before));
}), h('div', { class: 'dim' }, t('proposals.files'))];

function card(p) {
  const stale = p.head !== state.head;   // the server refuses it too: its list positions may name other things by now
  const key = what => ({ 'data-key': `${what}-${p.id}` });
  return h('div', { class: p.outcome ? 'prop done' : 'prop', 'data-key': `proposal-${p.id}` },
    h('b', {}, p.summary), h('div', { class: 'dim' }, nameOf(p.author)),
    p.outcome ? h('div', {}, p.outcome) : [
      files(p), h('div', {}, t('proposals.checks'), ' ', verdict(p.checks)),
      stale && h('div', { class: 'caution' }, t('proposals.stale')),
      h('div', { class: 'btns' }, !stale && button(t('proposals.apply'), () => apply(p), 'go', key('apply')),
        !stale && p.patch.length > 0 && button(state.preview?.id === p.id ? t('proposals.hide') : t('proposals.show'), () => show(p), '', key('show')),
        button(t('discard'), () => discard(p), '', key('discard')))]);
}

export function drawProposals(el) {
  const now = waiting();
  refresh(el, h('h5', {}, t('proposals'), now.length > 0 && h('span', { class: 'count' }, String(now.length))),
    state.waiting === null ? h('p', { class: 'bad' }, t('proposals.old'))
      : !now.length && h('p', { class: 'dim' }, t('proposals.none')),
    [...now].reverse().map(card), state.settled.map(card));
}
