// The way from an idea to a shared mod: the eight steps of GET /workflow as the page's navigation, each with how far it
// is and why. Under them, the open step's reason in full and its skills, and the way to the authoring page and the
// history.
import * as api from './api.js';
import { h, button, refresh, toast } from './dom.js';
import { state, update, updateQuietly } from './store.js';
import { t, told } from './i18n.js';

// The server's step: the part of the page it opens. Its name is step.<id>, and step.<id>.short where room is short.
const STEPS = {
  brief: 'brief', map: 'map', phases: 'phases', forces: 'forces', presentation: 'texts', implementation: 'implementation', build: 'build', ship: 'ship',
};
export const tabs = () => ({ ...Object.fromEntries(Object.entries(STEPS).map(([id, tab]) => [tab, t(`step.${id}`)])), history: t('history') });

const COLOURS = { empty: 'dim', started: 'caution', ready: 'ok', problems: 'bad' };   // of the words state.<state>

// What the server last said of one step; undefined while it is read, or when the server has no such route.
export const stepOf = id => state.workflow?.steps.find(s => s.id === id);

// The design came with the workflow: a server from before it has a document without these fields.
export const hasDesign = doc => Boolean(doc.brief && doc.implementation);
export const oldStudio = () => h('p', { class: 'notice' }, t('route.old'));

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
  if (!tab) { toast(t('route.popup')); return; }
  tab.document.title = tab.document.body.textContent = t('route.making');
  try {
    const { ticket } = await api.authoringTicket(opId);
    tab.opener = null;
    tab.location.replace(new URL(api.authoringUrl(opId, ticket), location.href));
  } catch (error) {
    tab.close();
    toast(t('route.noPage', { why: told(error.message) }));
  }
}

// ---- drawing

const sentence = said => { const text = told(said); return text.charAt(0).toUpperCase() + text.slice(1); };

function stepButton([id, tab]) {
  const found = stepOf(id);
  const name = t(`step.${id}`);
  const on = state.tab === tab;
  return button([h('b', {}, h('span', { class: 'long' }, name), h('span', { class: 'short' }, t(`step.${id}.short`))),
    h('small', { class: `state ${COLOURS[found?.state] ?? 'dim'}` }, found && t(`state.${found.state}`, { n: found.problems.length || 1 })), h('small', { class: 'reason' }, found && sentence(found.reason))],
  () => update({ tab }), on ? 'tab on' : 'tab', { 'data-key': `tab-${tab}`, 'aria-current': on && 'step', title: found && `${name}: ${told(found.reason)}` });
}

export function drawRoute(el) {
  el.hidden = !state.doc;
  if (!state.doc) return;
  read();
  const history = state.tab === 'history';
  const found = stepOf(Object.keys(STEPS).find(id => STEPS[id] === state.tab));
  refresh(el, h('nav', { class: 'tabs', 'aria-label': t('route.steps') }, Object.entries(STEPS).map(stepButton)),
    h('div', { class: 'standing' },
      h('p', { class: state.workflow === null ? 'caution' : 'dim' }, state.workflow === null ? t('route.old')
        : history ? t('route.history') : found && sentence(found.reason)),
      // The skills that say how the step is done: the same ones Claude Code follows, and the Studio's AI reads.
      !history && found?.skills?.length > 0 && h('small', { class: 'skills dim', title: t('route.skills.help') },
        t('route.skills', { names: found.skills.join(t('comma')) })),
      button(t('authoring'), () => openAuthoringPage(state.opId), '', { 'data-key': 'authoring', disabled: state.saving > 0,
        title: t('authoring.help') }),
      button(t('history'), () => update({ tab: 'history' }), history ? 'on' : '', { 'data-key': 'tab-history', 'aria-current': history && 'page' })));
}
