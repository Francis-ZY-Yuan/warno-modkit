// Implementation: what turns the design into a mod. A recipe is settings the studio builds from; code is a Python package
// that the modder's agent writes over MCP. Nothing here runs either.
import { h, button, field, refresh } from './dom.js';
import { state, update } from './store.js';
import { beatTable, missionPanel } from './beats.js';
import { set } from './editors.js';
import { copy } from './agent.js';
import { agentLine, drawAgentLine } from './build.js';
import { hasDesign, oldStudio, stepOf } from './route.js';
import { t, told } from './i18n.js';

const KINDS = ['recipe', 'code'];   // in words: implementation.<kind>, and its .says and .set
const path = key => ['implementation', key];

const picker = now => h('div', { class: 'kinds', role: 'group', 'aria-label': t('implementation.how') }, KINDS.map(kind =>
  button([h('b', {}, t(`implementation.${kind}`)), h('small', {}, t(`implementation.${kind}.says`))], () => { if (now !== kind) set(path('kind'), kind, t(`implementation.${kind}.set`)); },
    now === kind ? 'shown' : '', { 'data-key': `kind-${kind}`, 'aria-pressed': String(now === kind) })));

const named = identity => (key, says) => field(`identity-${key}`, identity[key], v => { set(['identity', key], v.trim(), t('edit.value', { what: says, value: v.trim() })); return true; },
  { required: true, spellcheck: 'false', 'aria-label': says, 'data-ptr': `/identity/${key}` });

function recipe({ flow, identity }) {
  const name = named(identity);
  const faults = (stepOf('implementation')?.problems ?? []).filter(f => f.where?.startsWith('/flow'));
  return [h('h3', {}, t('implementation.hold')),
    faults.length > 0 && h('ul', { class: 'advice faults' }, faults.map(f => h('li', {}, told(f.message)))),
    missionPanel(flow),
    h('h3', {}, t('implementation.order')),
    !flow.beats.length && h('p', { class: 'dim' }, t('implementation.noBeats')),
    beatTable({ flow }),
    h('h3', {}, t('implementation.mod')),
    h('dl', { class: 'facts' }, h('dt', {}, t('modFolder')), h('dd', {}, name('mod_folder', t('modFolder'))), h('dt', {}, t('scenario')), h('dd', {}, name('scenario', t('scenario'))))];
}

function code({ implementation: { package: name, content }, identity }) {
  const ask = t('implementation.ask', { op: state.opId });
  const text = (key, value, props) => field(`implementation-${key}`, value, v => { set(path(key), v.trim(), v.trim() ? t('edit.value', { what: t(`implementation.${key}`), value: v.trim() }) : t('edit.cleared', { what: t(`implementation.${key}`) })); return true; },
    { spellcheck: 'false', 'data-ptr': `/implementation/${key}`, ...props });
  const same = named(identity);   // the build refuses a package that names them otherwise than the document does
  drawAgentLine();
  return [
    h('div', { class: 'notice' }, h('p', {}, h('b', {}, t('implementation.writes')), ' ', t('implementation.reads')),
      agentLine, button(t('copyRequest'), () => copy(ask, t('copied.agent')), '', { 'data-key': 'copy-implement' })),
    h('h3', {}, t('implementation.where')),
    h('div', { class: 'under' },
      h('label', {}, h('span', { class: 'dim' }, t('implementation.package')), text('package', name, { pattern: '[A-Za-z_][A-Za-z0-9_]*', placeholder: t('implementation.package.none'), title: t('implementation.package.rule') })),
      h('label', {}, h('span', { class: 'dim' }, t('implementation.content')), text('content', content, { placeholder: t('implementation.content.one'), title: t('implementation.content.rule') }))),
    h('pre', {}, [[`${state.opId}/`, t('implementation.repo')], ['  operation.json', t('implementation.design')], [`  code/${name || '<package>'}/`, t('implementation.thePackage')],
      ['    __init__.py', t('implementation.init')]].map(([file, says], i, all) => `${file.padEnd(Math.max(...all.map(x => x[0].length)) + 4)}${says}`).join('\n')),
    h('h3', {}, t('implementation.provides')),
    h('dl', { class: 'facts' },
      h('dt', {}, h('code', {}, 'CONTENTS')), h('dd', {}, t('implementation.contents')),
      h('dt', {}, h('code', {}, 'profile()')), h('dd', {}, t('implementation.profile')),
      h('dt', {}, t('modName')), h('dd', {}, same('mod_folder', t('modName')), h('span', { class: 'at' }, t('implementation.same'))),
      h('dt', {}, t('scenario')), h('dd', {}, same('scenario', t('scenario')), h('span', { class: 'at' }, t('implementation.same')))),
    h('p', { class: 'caution' }, t('implementation.runs')),
    h('div', { class: 'btns' }, button(t('implementation.toBuild'), () => update({ tab: 'build' }), '', { 'data-key': 'to-build' }))];
}

export function drawImplementation(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  const { kind } = doc.implementation;
  refresh(el, h('h2', {}, t('step.implementation')), picker(kind), kind === 'code' ? code(doc) : recipe(doc));
}
