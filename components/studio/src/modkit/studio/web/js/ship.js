// Ship: what must be there before the modder uploads the mod with the game's own tool. This only looks.
import { h, button, refresh } from './dom.js';
import { state } from './store.js';
import { copy } from './agent.js';
import { oldStudio, stepOf } from './route.js';
import { t, told, toldBy } from './i18n.js';

// A row's detail in the page's language: the Workshop item's problems by their ids, when the row has them.
const detailOf = n => {
  const each = (n.problems ?? []).map(p => toldBy(`workshop.${p.id}`, p.values));
  return each.length && each.every(Boolean) ? each.join(t('semicolon')) : told(n.detail);
};

export function drawShip(el) {
  const step = stepOf('ship');
  if (!step) {
    refresh(el, h('h2', {}, t('step.ship')), state.workflow === null ? oldStudio() : h('p', { class: 'dim' }, t('ship.looking')));
    return;
  }
  const missing = step.needs.filter(n => !n.present);
  const ask = t('ship.ask', { op: state.opId, missing: missing.map(n => `${n.label} (${n.detail})`).join('; ') });
  refresh(el, h('h2', {}, t('step.ship')),
    h('p', { class: missing.length ? 'dim' : 'ok' }, missing.length ? t('ship.some', { there: step.needs.length - missing.length, all: step.needs.length }) : t('ship.all')),
    h('ul', { class: 'needs' }, step.needs.map(n => h('li', { class: n.present ? 'present' : '' },
      h('span', { class: n.present ? 'ok' : 'caution' }, n.present ? t('ship.there') : t('ship.missing')), h('b', {}, told(n.label)), h('small', { class: 'dim' }, detailOf(n))))),
    h('div', { class: 'notice' }, h('p', {}, h('b', {}, t('ship.nothing')), ' ', t('ship.how')),
      missing.length > 0 && button(t('ship.copy'), () => copy(ask, t('copied.agent')), '', { 'data-key': 'copy-ship' })));
}
