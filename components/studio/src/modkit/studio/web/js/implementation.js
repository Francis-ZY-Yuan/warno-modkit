// Implementation: what turns the design into a mod. A recipe is settings the studio builds from; code is a Python package
// that the modder's agent writes over MCP. Nothing here runs either.
import { h, button, field, refresh } from './dom.js';
import { state, select, update } from './store.js';
import { beatsInOrder, clock } from './doc.js';
import { set } from './editors.js';
import { copy } from './agent.js';
import { agentLine, drawAgentLine } from './build.js';
import { hasDesign, oldStudio } from './route.js';

const KINDS = [
  ['recipe', 'Recipe', 'Built from settings: a point to hold, with waves and messages at set times.'],
  ['code', 'Code', 'A Python package of its own, for what a recipe cannot do. Your agent writes it.'],
];
const path = key => ['implementation', key];

const picker = now => h('div', { class: 'kinds', role: 'group', 'aria-label': 'How it is implemented' }, KINDS.map(([kind, name, says]) =>
  button([h('b', {}, name), h('small', {}, says)], () => { if (now !== kind) set(path('kind'), kind, `Implement it as ${kind === 'code' ? 'code' : 'a recipe'}`); },
    now === kind ? 'shown' : '', { 'data-key': `kind-${kind}`, 'aria-pressed': String(now === kind) })));

const shown = v => (v === null ? 'none' : typeof v === 'object' ? JSON.stringify(v) : String(v));

function recipe({ flow }) {
  const params = Object.entries(flow.params);
  return [h('h3', {}, `The ${flow.recipe} recipe`),
    params.length ? h('dl', { class: 'facts' }, params.map(([k, v]) => [h('dt', {}, k), h('dd', {}, shown(v))]))
      : h('p', { class: 'caution' }, 'The recipe has no settings yet, so it cannot be built.'),
    h('h3', {}, 'What happens, in order'),
    flow.beats.length ? h('table', {}, beatsInOrder({ flow }).map(b => h('tr', {}, h('td', { class: 'num' }, clock(b.at_s)), h('td', {}, b.label || b.id),
      h('td', { class: 'dim' }, b.kind), h('td', {}, button('Show on the map', () => select({ type: 'beat', id: b.id }, 'map'), '', { 'data-key': `beat-show-${b.id}` })))))
      : h('p', { class: 'dim' }, 'No waves or messages yet.'),
    h('p', { class: 'dim' }, 'Ask your agent to change the settings and the beats. What it proposes waits under Proposals until you apply it.')];
}

function code({ implementation: { package: name, content }, identity }) {
  const ask = `In the WARNO Studio Operation ${state.opId}, write its implementation as a Python package over modkit.ops, from the brief, phases, objectives, endings and marks in its document. Start with get_workflow and get_operation.`;
  const text = (key, value, props) => field(`implementation-${key}`, value, v => { set(path(key), v.trim(), `Implementation, ${key}: ${v.trim() || 'cleared'}`); return true; },
    { spellcheck: 'false', 'data-ptr': `/implementation/${key}`, ...props });
  // The build refuses a package that names the mod or the scenario otherwise than the document does.
  const same = (key, says) => field(`identity-${key}`, identity[key], v => { set(['identity', key], v.trim(), `The ${says} is ${v.trim()}`); return true; },
    { required: true, spellcheck: 'false', 'aria-label': `The ${says}`, 'data-ptr': `/identity/${key}` });
  drawAgentLine();
  return [
    h('div', { class: 'notice' }, h('p', {}, h('b', {}, 'Your agent writes this over MCP.'), ' It reads the design from the steps before this one.'),
      agentLine, button('Copy the request', () => copy(ask, 'Copied. Paste it to your agent.'), '', { 'data-key': 'copy-implement' })),
    h('h3', {}, 'Where it lives'),
    h('div', { class: 'under' },
      h('label', {}, h('span', { class: 'dim' }, 'Package'), text('package', name, { pattern: '[A-Za-z_][A-Za-z0-9_]*', placeholder: 'Not named yet', title: 'A plain Python name: letters, digits and _' })),
      h('label', {}, h('span', { class: 'dim' }, 'Content'), text('content', content, { placeholder: 'The only one', title: 'A key of the package’s CONTENTS. Empty: the only one' }))),
    h('pre', {}, [[`${state.opId}/`, 'the Operation’s own repository'], ['  operation.json', 'the design, which you edit here'], [`  code/${name || '<package>'}/`, 'the package'],
      ['    __init__.py', 'CONTENTS and profile()']].map(([file, says], i, all) => `${file.padEnd(Math.max(...all.map(x => x[0].length)) + 4)}${says}`).join('\n')),
    h('h3', {}, 'What it must provide'),
    h('dl', { class: 'facts' },
      h('dt', {}, h('code', {}, 'CONTENTS')), h('dd', {}, 'By name, a function for each content that returns a modkit.ops Content.'),
      h('dt', {}, h('code', {}, 'profile()')), h('dd', {}, 'The Operation’s modkit.ops OpProfile.'),
      h('dt', {}, 'Mod name'), h('dd', {}, same('mod_folder', 'mod name'), h('span', { class: 'at' }, 'the same in the code and here')),
      h('dt', {}, 'Scenario'), h('dd', {}, same('scenario', 'scenario'), h('span', { class: 'at' }, 'the same in the code and here'))),
    h('p', { class: 'caution' }, 'Building it runs its code on this computer. Nothing of it runs when you open, import or check the Operation.'),
    h('div', { class: 'btns' }, button('Go to Build and trial', () => update({ tab: 'build' }), '', { 'data-key': 'to-build' }))];
}

export function drawImplementation(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  const { kind } = doc.implementation;
  refresh(el, h('h2', {}, 'Implementation'), picker(kind), kind === 'code' ? code(doc) : recipe(doc));
}
