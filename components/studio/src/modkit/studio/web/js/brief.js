// Brief: what the Operation is for, written before anything is built.
import { h, refresh } from './dom.js';
import { state } from './store.js';
import { sentences, words } from './editors.js';
import { hasDesign, oldStudio } from './route.js';

const LISTS = [
  ['goals', 'Goals', 'What it must do.', 'a goal', 'Add a goal, then Enter'],
  ['non_goals', 'Non-goals', 'What is left out on purpose.', 'a non-goal', 'Add something it leaves out'],
  ['anti_goals', 'Anti-goals', 'What would make it a failure, even if it works.', 'an anti-goal', 'Add something it must not become'],
  ['risks', 'Risks', 'What may go wrong, and what nobody has proven yet.', 'a risk', 'Add a risk'],
];

export function drawBrief(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  refresh(el, h('h2', {}, 'Brief'),
    h('section', { class: 'intent' }, h('h3', {}, 'Intent'),
      h('p', { class: 'dim' }, 'Who the player is, what happens, and what makes it fun.'),
      words(['brief', 'intent'], doc.brief.intent, 'Intent', { placeholder: 'A detachment must take the village, then hold it against two counter-attacks.' })),
    h('div', { class: 'quarters' }, LISTS.map(([key, title, says, what, placeholder]) => h('section', {},
      h('h3', {}, title, doc.brief[key].length > 0 && h('span', { class: 'at' }, String(doc.brief[key].length))),
      h('p', { class: 'dim' }, says), sentences(['brief', key], doc.brief[key], what, placeholder)))));
}
