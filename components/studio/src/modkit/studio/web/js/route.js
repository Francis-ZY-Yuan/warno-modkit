// The way from an idea to a shared mod: the eight steps of GET /workflow as the page's navigation, each with how far it
// is and why. Under them, the open step's reason in full, and the way to the authoring page and the history.
import * as api from './api.js';
import { h, button, refresh, toast } from './dom.js';
import { state, update, updateQuietly } from './store.js';

// The server's step: the part of the page it opens, its name, and the name where room is short.
const STEPS = {
  brief: ['brief', 'Brief'], map: ['map', 'Map and zones', 'Map'], phases: ['phases', 'Phases and objectives', 'Phases'],
  forces: ['forces', 'Forces and deck', 'Forces'], presentation: ['texts', 'Presentation'],
  implementation: ['implementation', 'Implementation'], build: ['build', 'Build and trial', 'Build'], ship: ['ship', 'Ship'],
};
export const TABS = { ...Object.fromEntries(Object.values(STEPS).map(([tab, name]) => [tab, name])), history: 'History' };

const WORDS = { empty: ['Not started', 'dim'], started: ['Started', 'caution'], ready: ['Ready', 'ok'], problems: ['Problem', 'bad'] };
const OLD = 'This studio was started before it knew the workflow. Stop it in its terminal (Ctrl+C), start it again, and reload this page.';

// What the server last said of one step; undefined while it is read, or when the server has no such route.
export const stepOf = id => state.workflow?.steps.find(s => s.id === id);

// The design came with the workflow: a server from before it has a document without these fields.
export const hasDesign = doc => Boolean(doc.brief && doc.implementation);
export const oldStudio = () => h('p', { class: 'notice' }, OLD);

// ---- reading it: again after every change, and when a step is opened, since what Ship asks for lies outside the document

let asked = null;
async function read() {
  const { opId, head, tab, saving } = state;
  const key = `${opId} ${head} ${tab}`;
  if (saving || asked === key) return;
  asked = key;
  let found = null;
  try { found = await api.workflow(opId); } catch (error) {
    if (error.status !== 404) {   // the server is busy or stopped: what is shown stays, and a later draw asks again
      setTimeout(() => { if (asked === key) { asked = null; updateQuietly({}); } }, 4000);
      return;
    }
  }
  if (asked !== key || JSON.stringify(found) === JSON.stringify(state.workflow)) return;
  // Only the pages that show more of it than this navigation does are drawn again.
  (['phases', 'implementation', 'ship'].includes(state.tab) ? update : updateQuietly)({ workflow: found });
}
addEventListener('focus', () => { asked = null; if (state.doc) read(); });

// ---- the authoring page, in a tab of its own

// The tab opens with the press, or the browser blocks it. What keeps the page from being made is said here, not there.
export async function openAuthoringPage(opId) {
  const tab = open('', '_blank');
  if (!tab) { toast('The browser blocked the new tab. Allow pop-ups for the studio, then press it again.'); return; }
  tab.document.title = 'Making the authoring page…';
  try {
    await api.authoringPage(opId);
    tab.opener = null;
    tab.location.replace(new URL(api.authoringUrl(opId), location.href));
  } catch (error) {
    tab.close();
    toast(`The authoring page could not be opened: ${error.message}`);
  }
}

// ---- drawing

const sentence = text => text.charAt(0).toUpperCase() + text.slice(1);

function stepButton([id, [tab, name, short]]) {
  const found = stepOf(id);
  const [word, cls] = WORDS[found?.state] ?? ['', 'dim'];
  const many = found?.state === 'problems' && found.problems.length > 1;
  const on = state.tab === tab;
  return button([h('b', {}, h('span', { class: 'long' }, name), h('span', { class: 'short' }, short ?? name)),
    h('small', { class: `state ${cls}` }, many ? `${found.problems.length} problems` : word), h('small', { class: 'reason' }, found && sentence(found.reason))],
  () => update({ tab }), on ? 'tab on' : 'tab', { 'data-key': `tab-${tab}`, 'aria-current': on && 'step', title: found && `${name}: ${found.reason}` });
}

export function drawRoute(el) {
  el.hidden = !state.doc;
  if (!state.doc) return;
  read();
  const history = state.tab === 'history';
  const found = stepOf(Object.keys(STEPS).find(id => STEPS[id][0] === state.tab));
  refresh(el, h('nav', { class: 'tabs', 'aria-label': 'The steps of an Operation' }, Object.entries(STEPS).map(stepButton)),
    h('div', { class: 'standing' },
      h('p', { class: state.workflow === null ? 'caution' : 'dim' }, state.workflow === null ? OLD
        : history ? 'Every change, newest first. Restoring one is a change too, so nothing is lost.' : found && sentence(found.reason)),
      button('Authoring page', () => openAuthoringPage(state.opId), '', { 'data-key': 'authoring', disabled: state.saving > 0,
        title: 'The whole design as one page to read and to show others. It opens in a new tab.' }),
      button('History', () => update({ tab: 'history' }), history ? 'on' : '', { 'data-key': 'tab-history', 'aria-current': history && 'page' })));
}
