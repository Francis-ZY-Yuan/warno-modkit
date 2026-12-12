// The top bar: the Operation, the tabs, the AI picker.
import { h, button, choice, refresh } from './dom.js';
import { state, update } from './store.js';
import { isDrawer, rightOpen, toggleRight } from './layout.js';
import { toggle } from './comments.js';
import { openProviders } from './providers.js';

export const TABS = { map: 'Map', forces: 'Deck and forces', texts: 'Texts', history: 'History', build: 'Build' };

export function chosenProvider() {
  const want = state.provider ?? localStorage.getItem('studio.provider');
  return state.providers.find(p => p.id === want) ?? state.providers.find(p => p.configured) ?? state.providers[0];
}

function pick(id) {
  localStorage.setItem('studio.provider', id);
  update({ provider: id });
}

export function drawBar(el) {
  const { doc, status } = state;
  const ai = chosenProvider();
  refresh(el,
    doc && button('‹ Operations', () => { location.hash = ''; }, 'bare'),
    h('b', { title: doc?.identity.name }, doc ? doc.identity.name : 'WARNO Studio'),
    doc && h('span', { class: 'dim mapname' }, doc.map.stock),
    doc && h('nav', { class: 'tabs', 'data-comment-free': true }, Object.entries(TABS).map(([id, name]) =>
      button(name, () => update({ tab: id }), state.tab === id ? 'tab on' : 'tab',
        { 'data-key': `tab-${id}`, 'aria-current': state.tab === id && 'page' }))),
    state.saving > 0 && h('span', { class: 'dim' }, 'Saving…'),
    h('span', { class: 'end' },
      status?.configured && !status.verified && h('span', { class: 'chip', title: status.message },
        h('span', { class: 'long' }, `Game build ${status.game_build} not verified`),
        h('span', { class: 'short' }, `${status.game_build} unverified`)),
      ai && h('label', {}, h('span', { class: 'long' }, 'AI: '), choice('provider', ai.id,
        state.providers.map(p => [p.id, p.configured ? p.id : `${p.id} (not set up)`]), pick)),
      button('Comment', toggle, state.commenting ? 'on' : '', { 'data-key': 'comment', 'data-comment-free': true,
        'aria-pressed': String(state.commenting), title: 'Pin comments to the app (C)' }),
      button(ai ? [h('span', { class: 'long' }, 'AI settings'), h('span', { class: 'short' }, '⚙')] : 'Set up an AI', openProviders, '',
        { 'aria-label': ai ? 'AI settings' : 'Set up an AI', title: ai && 'AI settings' }),
      doc && isDrawer() && button('Inspector, AI', toggleRight, rightOpen() ? 'on' : '', { 'data-key': 'drawer', 'aria-expanded': String(rightOpen()) })));
}
