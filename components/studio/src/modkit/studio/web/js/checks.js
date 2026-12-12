// The checks strip: the results for the document as it is now. A failing check leads to what it is about.
import { h, button, refresh } from './dom.js';
import { state, select } from './store.js';
import { locate } from './doc.js';
import { draftMessage } from './ai.js';

const askToFix = bad => () => draftMessage(`Fix these failing checks:\n${bad.map(c => `- ${c.message}`).join('\n')}`);

export function drawChecks(el) {
  const { checks, checking, doc, saving, status } = state;
  const warming = checking && status?.checks_ready === false;
  const title = warming ? 'Checks warming up…' : checking || saving ? 'Checking the change…' : 'Checks, run on every change';
  if (!checks) {
    refresh(el, h('h5', {}, warming ? title : 'Checks'), h('p', { class: 'dim' }, warming
      ? 'The first check reads the stock game files, which takes about half a minute. You can edit meanwhile.'
      : checking ? 'Running…' : 'No results.'));
    return;
  }
  const bad = checks.filter(c => !c.ok);
  refresh(el, h('h5', {}, title),
    h('div', { class: 'sum' }, h('span', { class: 'ok' }, `● ${checks.length - bad.length} pass`),
      bad.length > 0 && [h('span', { class: 'bad' }, `● ${bad.length} fail`), button('Fix with AI', askToFix(bad), 'go')]),
    bad.map(c => {
      const there = locate(doc, c.where);
      return button(c.message, () => select(there.sel, there.tab), 'check', { disabled: !there, title: c.id, 'data-ptr': c.where });
    }));
}
