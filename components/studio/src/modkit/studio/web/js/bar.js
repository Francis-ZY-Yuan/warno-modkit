// The top bar: the Operation, the tabs, the AI picker.
import { h, button, choice, refresh } from './dom.js';
import { state, update } from './store.js';
import { openProviders } from './providers.js';

const TABS = { map: 'Map', forces: 'Deck and forces', texts: 'Texts', history: 'History', build: 'Build' };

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
    h('b', {}, doc ? doc.identity.name : 'WARNO Studio'),
    doc && h('span', { class: 'dim' }, doc.map.stock),
    doc && h('nav', { class: 'tabs' }, Object.entries(TABS).map(([id, name]) =>
      button(name, () => update({ tab: id }), state.tab === id ? 'tab on' : 'tab',
        { 'data-key': `tab-${id}`, 'aria-current': state.tab === id && 'page' }))),
    state.saving > 0 && h('span', { class: 'dim' }, 'Saving and checking…'),
    h('span', { class: 'end' },
      status?.configured && !status.verified && h('span', { class: 'chip', title: status.message },
        `Game build ${status.game_build} not verified`),
      ai && h('label', {}, 'AI: ', choice('provider', ai.id,
        state.providers.map(p => [p.id, p.configured ? p.id : `${p.id} (not set up)`]), pick)),
      button(ai ? 'AI settings' : 'Set up an AI', openProviders)));
}
