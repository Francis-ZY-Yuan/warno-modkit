// The AI panel: a conversation, and proposals that change nothing until Apply.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, change, fail } from './store.js';
import { applied } from './patch.js';
import { chosenProvider } from './bar.js';
import { showRight } from './layout.js';

const IDEAS = ['Add an enemy tank wave from the north after five minutes.', 'Give the player a small armoured deck.'];

let log, input, send, clear;
let shown = 0;   // entries at the last draw: a new one scrolls into view

export function draftMessage(text) {
  showRight();
  document.body.classList.remove('right-shut');   // a hidden field takes no focus, and the redraw comes later
  input.value = text;
  input.focus();
}

async function ask() {
  const text = input.value.trim();
  const ai = chosenProvider();
  if (!text || state.asking || !ai) return;
  const { opId, head, chat: before } = state;
  const chat = [...before, { role: 'user', content: text }];
  input.value = '';
  update({ chat, asking: true });
  try {
    const { reply, proposal } = await api.chat(opId, ai.id, chat.map(({ role, content, proposal }) => ({ role, content: content || proposal?.summary || '…' })));
    if (state.opId !== opId) return;
    update({ chat: [...state.chat, { role: 'assistant', content: reply ?? '', proposal, head }], asking: false });
  } catch (error) {
    fail(error);
    if (state.opId !== opId) return;
    update({ chat: state.chat.filter(m => m !== chat.at(-1)), asking: false });
    if (!input.value) input.value = text;
  }
}

const settle = (pid, outcome) => update({
  chat: state.chat.map(m => (m.proposal?.id === pid ? { ...m, outcome } : m)),
  preview: state.preview?.id === pid ? null : state.preview,
});

function apply(pid) {
  settle(pid, 'Applying…');
  let gone = false;   // applied or discarded in another tab, or the studio was restarted since
  change(opId => api.applyProposal(opId, pid).catch(error => { gone = error.status === 404; throw error; }))
    .then(ok => settle(pid, ok ? 'Applied' : gone ? 'No longer available. Ask again.' : null));
}

async function discard(pid) {
  try {
    await api.discardProposal(state.opId, pid).catch(error => { if (error.status !== 404) throw error; });
    settle(pid, 'Discarded');
  } catch (error) { fail(error); }
}

function show({ id, patch }) {
  if (state.preview?.id === id) { update({ preview: null }); return; }
  try {
    update({ preview: { id, doc: applied(state.doc, patch) }, tab: 'map' });
  } catch {
    fail(new Error('This proposal no longer fits the Operation. Ask again.'));
  }
}

function card({ proposal, outcome, head }) {
  const stale = head !== state.head;   // the server refuses it too: its list positions may name other things by now
  const bad = (proposal.checks ?? []).filter(c => !c.ok);
  return h('div', { class: outcome ? 'prop done' : 'prop' },
    h('b', {}, 'Proposed change'), h('div', {}, proposal.summary),
    h('div', {}, 'Checks: ', bad.length
      ? [h('span', { class: 'bad' }, `${bad.length} would fail`), h('div', { class: 'fails', tabindex: '0' }, bad.map(c => h('div', {}, c.message)))]
      : h('span', { class: 'ok' }, 'all pass')),
    outcome ? h('div', { class: 'dim' }, outcome) : [
      stale && h('div', { class: 'dim' }, 'The Operation has changed since this was proposed. Ask again.'),
      h('div', { class: 'btns' }, !stale && button('Apply', () => apply(proposal.id), 'go'),
        !stale && button(state.preview?.id === proposal.id ? 'Hide' : 'Show on map', () => show(proposal)),
        button('Discard', () => discard(proposal.id)))]);
}

function setUp(el) {
  log = h('div', { id: 'ailog' });
  input = h('textarea', { 'aria-label': 'Message to the AI',
    onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); } } });
  send = button('Send', ask, 'go');
  clear = button('Clear', () => update({ chat: [], preview: null }), 'bare', { title: 'Forget this conversation' });
  el.append(h('h5', {}, 'AI', clear), log, h('div', { class: 'ask' }, input, send));
}

export function drawAi(el) {
  if (!log) setUp(el);
  const ai = chosenProvider();
  send.disabled = state.asking || !ai;
  clear.hidden = state.asking || !state.chat.length;
  input.placeholder = ai ? 'Ask for a change' : 'Set up an AI first (top right)';
  refresh(log,
    !state.chat.length && [h('p', { class: 'dim' }, 'Describe a change. The AI proposes it, and nothing changes until you apply it.'),
      ai && h('div', { class: 'ideas' }, IDEAS.map(text => button(text, () => draftMessage(text))))],
    state.chat.map(m => [m.content && h('div', { class: `msg ${m.role}` }, m.content), m.proposal && card(m)]),
    state.asking && h('p', { class: 'dim' }, 'Working…'));
  const entries = state.chat.length + Number(state.asking);
  if (entries !== shown && log.lastElementChild) log.scrollTop = log.lastElementChild.offsetTop - log.offsetTop;   // its start, not its end
  shown = entries;
}
