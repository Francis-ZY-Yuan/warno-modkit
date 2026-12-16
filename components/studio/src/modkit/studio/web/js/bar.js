// The top bar: the Operation, the game builds, comments and the agent.
import { h, button, choice, refresh } from './dom.js';
import { state, update, fail } from './store.js';
import { LANGUAGES, language, setLanguage, t } from './i18n.js';
import { isDrawer, rightOpen, toggleRight } from './layout.js';
import { toggle } from './comments.js';
import { versionControl } from './version.js';
import { connectControl } from './agent.js';
import { waiting } from './proposals.js';

export function drawBar(el) {
  const { doc } = state;
  const asks = doc ? waiting().length : 0;
  refresh(el,
    doc && button(t('bar.back'), () => { location.hash = ''; }, 'bare'),
    h('b', { title: doc?.identity.name }, doc ? doc.identity.name : 'WARNO Studio'),
    doc && h('span', { class: 'dim mapname' }, doc.map.stock),
    state.saving > 0 && h('span', { class: 'dim' }, t('bar.saving')),
    versionControl(),
    h('span', { class: 'end' },
      choice('language', language(), Object.entries(LANGUAGES).map(([id, { name }]) => [id, name]),
        id => setLanguage(id).then(() => update(), fail), { 'aria-label': t('bar.language'), title: t('bar.language'), 'data-comment-free': true }),
      button(t('bar.comment'), toggle, state.commenting ? 'on' : '', { 'data-key': 'comment', 'data-comment-free': true,
        'aria-pressed': String(state.commenting), title: t('bar.comment.help') }),
      connectControl(),
      doc && isDrawer() && button([t('bar.drawer'), asks > 0 && h('span', { class: 'count' }, String(asks))], toggleRight, rightOpen() ? 'on' : '', { 'data-key': 'drawer', 'aria-expanded': String(rightOpen()) })));
}
