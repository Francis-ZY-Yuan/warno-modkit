// Brief: what the Operation is for, written before anything is built.
import { h, refresh } from './dom.js';
import { state } from './store.js';
import { sentences, words } from './editors.js';
import { hasDesign, oldStudio } from './route.js';
import { t } from './i18n.js';

const LISTS = [   // the words of each: brief.<list>, and its .says, .one and .add
  ['goals'],
  ['non_goals'],
  ['anti_goals'],
  ['risks'],
];

export function drawBrief(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  refresh(el, h('h2', {}, t('step.brief')),
    h('section', { class: 'intent' }, h('h3', {}, t('brief.intent')),
      h('p', { class: 'dim' }, t('brief.intent.says')),
      words(['brief', 'intent'], doc.brief.intent, t('brief.intent'), { placeholder: t('brief.intent.example') })),
    h('div', { class: 'quarters' }, LISTS.map(([key]) => h('section', {},
      h('h3', {}, t(`brief.${key}`), doc.brief[key].length > 0 && h('span', { class: 'at' }, String(doc.brief[key].length))),
      h('p', { class: 'dim' }, t(`brief.${key}.says`)), sentences(['brief', key], doc.brief[key], t(`brief.${key}.one`), t(`brief.${key}.add`))))));
}
