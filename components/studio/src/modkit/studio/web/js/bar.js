// The top bar: the Operation, the game builds, comments and the agent.
import { h, button, refresh } from './dom.js';
import { state } from './store.js';
import { isDrawer, rightOpen, toggleRight } from './layout.js';
import { toggle } from './comments.js';
import { versionControl } from './version.js';
import { connectControl } from './agent.js';
import { waiting } from './proposals.js';

export function drawBar(el) {
  const { doc } = state;
  const asks = doc ? waiting().length : 0;
  refresh(el,
    doc && button('‹ Operations', () => { location.hash = ''; }, 'bare'),
    h('b', { title: doc?.identity.name }, doc ? doc.identity.name : 'WARNO Studio'),
    doc && h('span', { class: 'dim mapname' }, doc.map.stock),
    state.saving > 0 && h('span', { class: 'dim' }, 'Saving…'),
    versionControl(),
    h('span', { class: 'end' },
      button('Comment', toggle, state.commenting ? 'on' : '', { 'data-key': 'comment', 'data-comment-free': true,
        'aria-pressed': String(state.commenting), title: 'Pin a comment for your AI to anything here (C)' }),
      connectControl(),
      doc && isDrawer() && button(['Inspector, proposals', asks > 0 && h('span', { class: 'count' }, String(asks))], toggleRight, rightOpen() ? 'on' : '', { 'data-key': 'drawer', 'aria-expanded': String(rightOpen()) })));
}
