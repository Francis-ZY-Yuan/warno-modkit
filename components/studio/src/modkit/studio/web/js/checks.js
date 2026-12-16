// The checks strip: the results for the document as it is now. A failing check leads to what it is about.
import { h, button, refresh } from './dom.js';
import { state, select } from './store.js';
import { locate } from './doc.js';
import { copy } from './agent.js';
import { t, told } from './i18n.js';

// The design's checks are advice: a build does not wait for them.
export const isAdvice = c => c.id.startsWith('design-');

const askToFix = bad => () => copy(`${t('checks.ask', { op: state.opId })}\n${bad.map(c => `- ${c.message}`).join('\n')}`, t('copied.ai'));

export function drawChecks(el) {
  const { checks, checking, doc, saving, status } = state;
  const warming = checking && status?.checks_ready === false;
  const title = warming ? t('checks.warming') : checking || saving ? t('checks.checking') : t('checks');
  if (!checks) {
    refresh(el, h('h5', {}, warming ? title : t('checks')), h('p', { class: 'dim' }, warming
      ? t('checks.first')
      : checking ? t('checks.running') : t('checks.none')));
    return;
  }
  const failed = checks.filter(c => !c.ok);
  const advice = failed.filter(isAdvice);
  const bad = failed.filter(c => !isAdvice(c));
  const line = cls => c => {
    const there = locate(doc, c.where);
    return button(told(c.message), () => select(there.sel, there.tab), cls, { disabled: !there, title: c.id, 'data-ptr': c.where });
  };
  refresh(el, h('h5', {}, title),
    h('div', { class: 'sum' }, h('span', { class: 'ok' }, t('checks.pass', { n: checks.length - failed.length })),
      bad.length > 0 && [h('span', { class: 'bad' }, t('checks.fail', { n: bad.length })), button(t('checks.copy'), askToFix(bad), '', { title: t('checks.copy.help') })]),
    bad.map(line('check')),
    advice.length > 0 && [h('h5', {}, t('checks.advice', { n: advice.length })), advice.map(line('check advice'))]);
}
