// The checks strip: the results for the document as it is now. A failing check leads to what it is about.
import { h, button, refresh } from './dom.js';
import { state, select } from './store.js';
import { locate } from './doc.js';
import { copy } from './agent.js';

// The design's checks are advice: a build does not wait for them.
export const isAdvice = c => c.id.startsWith('design-');

const askToFix = bad => () => copy(`In the WARNO Studio Operation ${state.opId}, propose a change that fixes these failing checks:\n${
  bad.map(c => `- ${c.message}`).join('\n')}`, 'Copied. Paste it to your AI.');

export function drawChecks(el) {
  const { checks, checking, doc, saving, status } = state;
  const warming = checking && status?.checks_ready === false;
  const title = warming ? 'Checks warming up…' : checking || saving ? 'Checking the change…' : 'Checks';
  if (!checks) {
    refresh(el, h('h5', {}, warming ? title : 'Checks'), h('p', { class: 'dim' }, warming
      ? 'The first check reads the stock game files, which takes about half a minute. You can edit meanwhile.'
      : checking ? 'Running…' : 'No results.'));
    return;
  }
  const failed = checks.filter(c => !c.ok);
  const advice = failed.filter(isAdvice);
  const bad = failed.filter(c => !isAdvice(c));
  const line = cls => c => {
    const there = locate(doc, c.where);
    return button(c.message, () => select(there.sel, there.tab), cls, { disabled: !there, title: c.id, 'data-ptr': c.where });
  };
  refresh(el, h('h5', {}, title),
    h('div', { class: 'sum' }, h('span', { class: 'ok' }, `${checks.length - failed.length} pass`),
      bad.length > 0 && [h('span', { class: 'bad' }, `${bad.length} fail`), button('Copy for your AI', askToFix(bad), '', { title: 'A request to fix these, to paste to your AI' })]),
    bad.map(line('check')),
    advice.length > 0 && [h('h5', {}, `Advice on the design (${advice.length})`), advice.map(line('check advice'))]);
}
