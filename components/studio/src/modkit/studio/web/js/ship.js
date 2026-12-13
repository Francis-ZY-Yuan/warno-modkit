// Ship: what must be there before the modder uploads the mod with the game's own tool. This only looks.
import { h, button, refresh } from './dom.js';
import { state } from './store.js';
import { copy } from './agent.js';
import { oldStudio, stepOf } from './route.js';

export function drawShip(el) {
  const step = stepOf('ship');
  if (!step) {
    refresh(el, h('h2', {}, 'Ship'), state.workflow === null ? oldStudio() : h('p', { class: 'dim' }, 'Looking at what is there…'));
    return;
  }
  const missing = step.needs.filter(n => !n.present);
  const ask = `In the WARNO Studio Operation ${state.opId}, prepare what is still missing to share the mod, as the warno-ship skill says: ${
    missing.map(n => `${n.label} (${n.detail})`).join('; ')}. Upload nothing.`;
  refresh(el, h('h2', {}, 'Ship'),
    h('p', { class: missing.length ? 'dim' : 'ok' }, missing.length ? `${step.needs.length - missing.length} of ${step.needs.length} are there.` : 'Everything is there.'),
    h('ul', { class: 'needs' }, step.needs.map(n => h('li', { class: n.present ? 'present' : '' },
      h('span', { class: n.present ? 'ok' : 'caution' }, n.present ? 'There' : 'Missing'), h('b', {}, n.label), h('small', { class: 'dim' }, n.detail)))),
    h('div', { class: 'notice' }, h('p', {}, h('b', {}, 'The studio uploads nothing.'), ' When all of this is there, you upload the mod yourself with the game’s own tool.'),
      missing.length > 0 && button('Copy a request for what is missing', () => copy(ask, 'Copied. Paste it to your agent.'), '', { 'data-key': 'copy-ship' })));
}
