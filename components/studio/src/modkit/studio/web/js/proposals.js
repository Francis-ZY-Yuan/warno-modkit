// Proposals: changes an agent asks for. They change nothing until the modder applies one.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, change, fail } from './store.js';
import { look, nameOf } from './agent.js';
import { applied } from './patch.js';
import { isAdvice } from './checks.js';

const RESTART = 'This studio was started before it could list proposals. Stop it in its terminal (Ctrl+C), start it again, and reload this page.';
const KEPT = 3;   // settled cards that stay in sight

const settled = () => state.settled.map(p => p.id);
export const waiting = () => (state.waiting ?? []).filter(p => !settled().includes(p.id));

const settle = (p, outcome) => update({
  settled: [{ ...p, outcome }, ...state.settled.filter(x => x.id !== p.id)].slice(0, KEPT),
  preview: state.preview?.id === p.id ? null : state.preview,
});
const unsettle = p => update({ settled: state.settled.filter(x => x.id !== p.id) });

function apply(p) {
  settle(p, 'Applying…');
  let gone = false;   // applied or discarded in another tab, or the studio was restarted since
  change(opId => api.applyProposal(opId, p.id).catch(error => { gone = error.status === 404; throw error; }))
    .then(ok => { if (ok) settle(p, 'Applied'); else if (gone) settle(p, 'No longer available'); else unsettle(p); look(); });
}

async function discard(p) {
  try {
    await api.discardProposal(state.opId, p.id).catch(error => { if (error.status !== 404) throw error; });
    settle(p, 'Discarded');
  } catch (error) { fail(error); }
}

function show({ id, patch }) {
  if (state.preview?.id === id) { update({ preview: null }); return; }
  try {
    update({ preview: { id, doc: applied(state.doc, patch) }, tab: 'map' });
  } catch {
    fail(new Error('This proposal no longer fits the Operation. Ask for it again.'));
  }
}

function verdict(checks) {
  if (!checks) return h('span', { class: 'dim' }, 'not run');
  const bad = checks.filter(c => !c.ok && !isAdvice(c));
  return bad.length
    ? [h('span', { class: 'bad' }, `${bad.length} would fail`), h('div', { class: 'fails', tabindex: '0' }, bad.map(c => h('div', {}, c.message)))]
    : h('span', { class: 'ok' }, 'all pass');
}

// The files of the Operation's code that it would write, each whole.
const opened = new Set();
const files = p => p.files?.length > 0 && [p.files.map(f => {
  const key = `${p.id} ${f.path}`;
  return h('details', { open: opened.has(key), ontoggle: e => (e.target.open ? opened.add(key) : opened.delete(key)) },
    h('summary', { 'data-key': `file-${key}` }, `${f.path}: ${f.text === null ? 'deleted' : f.before === null ? 'new' : 'changed'}`), h('pre', {}, f.text ?? f.before));
}), h('div', { class: 'dim' }, 'Applying writes the files and runs nothing. Only a build runs them, and it asks you first.')];

function card(p) {
  const stale = p.head !== state.head;   // the server refuses it too: its list positions may name other things by now
  const key = what => ({ 'data-key': `${what}-${p.id}` });
  return h('div', { class: p.outcome ? 'prop done' : 'prop', 'data-key': `proposal-${p.id}` },
    h('b', {}, p.summary), h('div', { class: 'dim' }, nameOf(p.author)),
    p.outcome ? h('div', {}, p.outcome) : [
      files(p), h('div', {}, 'Checks: ', verdict(p.checks)),
      stale && h('div', { class: 'caution' }, 'The Operation has changed since this was proposed. Ask for it again.'),
      h('div', { class: 'btns' }, !stale && button('Apply', () => apply(p), 'go', key('apply')),
        !stale && p.patch.length > 0 && button(state.preview?.id === p.id ? 'Hide' : 'Show on map', () => show(p), '', key('show')),
        button('Discard', () => discard(p), '', key('discard')))]);
}

export function drawProposals(el) {
  const now = waiting();
  refresh(el, h('h5', {}, 'Proposals', now.length > 0 && h('span', { class: 'count' }, String(now.length))),
    state.waiting === null ? h('p', { class: 'bad' }, RESTART)
      : !now.length && h('p', { class: 'dim' }, 'Nothing waiting. Ask your AI for a change, or pin a comment for it. What it proposes appears here, and changes nothing until you apply it.'),
    [...now].reverse().map(card), state.settled.map(card));
}
