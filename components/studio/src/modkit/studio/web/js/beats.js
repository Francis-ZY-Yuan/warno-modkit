// The recipe by hand: what the mission is set to, and its beats (opdoc: HoldParams, WaveParams, HintParams). The same
// panels stand on the Implementation page and in the inspector. A text a setting names is written right here, and goes
// into the Operation's dictionaries under its token.
import { h, button, choice, field, row, toast } from './dom.js';
import { edit, select, state } from './store.js';
import { pointer, put } from './patch.js';
import { beatsInOrder, clock } from './doc.js';
import { at, leaving, nextId, still } from './editors.js';
import { unitField } from './combo.js';
import { about, card, nameOf, unitOf } from './units.js';

const DIALOG = 'Scripting/Dialog';
const SCREEN = 'Scripting/Localization';
const KINDS = { wave: 'Wave', hint: 'Message' };
const SIDES = [['enemy', 'Enemy'], ['ally', 'Friendly']];
export const kindOf = b => KINDS[b.kind] ?? b.kind;
export const titleOf = b => b.label || b.id;

// ---- times: 4:30, 1:04:30, or a number of seconds

export function secondsOf(text) {
  const parts = text.trim().split(':');
  if (parts.length > 3 || !parts.every(p => /^\d+$/.test(p)) || parts.slice(1).some(p => Number(p) > 59)) return null;
  return parts.reduce((sum, p) => sum * 60 + Number(p), 0);
}

const timeField = (key, value, commit, label, least = 0) => field(key, value == null ? '' : clock(value), typed => {
  const s = secondsOf(typed);
  if (s === null || s < least) { toast('Write a time as minutes:seconds, such as 4:30.'); return false; }
  commit(s);
  return true;
}, { required: true, class: 'time', title: 'Minutes:seconds', placeholder: 'm:ss', 'aria-label': label });

// ---- changes

const indexOf = (doc, id) => doc.flow.beats.findIndex(b => b.id === id);
const beatAt = (doc, id) => (indexOf(doc, id) < 0 ? null : ['flow', 'beats', indexOf(doc, id)]);

// Set a member of a beat, or with `of` 'params' one of its settings.
export const setBeat = (b, key, value, what, ...of) => edit(`${titleOf(b)}: ${what}`, doc => {
  const path = beatAt(doc, b.id);
  return path && [put(at(doc, [...path, ...of]), key, value, ...path, ...of)];
});
export const moveBeat = (b, at_s) => setBeat(b, 'at_s', at_s, `at ${clock(at_s)}`);

// How often a token is named: by the mission's settings and by every beat.
const named = (doc, token) => [doc.flow.params, ...doc.flow.beats.map(b => b.params)].flatMap(p => Object.values(p)).filter(v => v === token).length;

// A token holds ten characters (modkit.core.trad), the prefix's among them.
function freeToken(doc) {
  const taken = new Set(Object.values(doc.texts).flatMap(tokens => Object.keys(tokens)));
  let n = 1;
  while (taken.has(`${doc.identity.prefix}_msg${n}`)) n += 1;
  return `${doc.identity.prefix}_msg${n}`;
}
const write = (doc, dict, token, text) => (doc.texts[dict]?.[token] ? [put(doc.texts[dict][token], 'US', text, 'texts', dict, token)]
  : [...(doc.texts[dict] ? [] : [{ op: 'add', path: pointer('texts', dict), value: {} }]), { op: 'add', path: pointer('texts', dict, token), value: { US: text } }]);
// A text nothing names any more goes with what named it; the history keeps it.
const drop = (doc, token) => (token && named(doc, token) === 1 && doc.texts[SCREEN]?.[token] ? [{ op: 'remove', path: pointer('texts', SCREEN, token) }] : []);

export function removeBeat(b) {
  select(null);
  edit(`Remove ${titleOf(b)}`, doc => {
    const path = beatAt(doc, b.id);
    return path && [{ op: 'remove', path: pointer(...path) }, ...drop(doc, b.kind === 'hint' ? b.params.text : b.params.hint)];
  });
}

// A new beat comes two minutes after the last.
const next = doc => (doc.flow.beats.length ? Math.round(Math.max(...doc.flow.beats.map(b => b.at_s))) + 120 : 60);

function addWave(unit) {
  const { doc } = state;
  const id = nextId(doc.flow.beats, 'wave');
  const spawn = doc.points.find(p => p.id !== doc.flow.params.hold_at)?.id ?? doc.points[0].id;
  const value = { id, kind: 'wave', at_s: next(doc), label: `Wave ${id.slice(4)}`, params: { units: [{ unit, count: 1, transport: null }], spawn, route: [], side: 'enemy', hint: null } };
  edit(`Add wave ${id.slice(4)}`, () => [{ op: 'add', path: '/flow/beats/-', value }]);
  select({ type: 'beat', id });
}

function addMessage(text) {
  const { doc } = state;
  const id = nextId(doc.flow.beats, 'hint');
  const token = freeToken(doc);
  const value = { id, kind: 'hint', at_s: next(doc), label: `Message ${id.slice(4)}`, params: { text: token } };
  edit(`Add message: ${text}`, now => [...write(now, SCREEN, token, text), { op: 'add', path: '/flow/beats/-', value }]);
  select({ type: 'beat', id });
}

// ---- the words a setting names

// `token` is the one that is read now, which may be a default; null when the setting names none. `name(token)` gives
// the patch that makes the setting name a new token, and `clear` the one that makes it name none.
function words(key, { token, dict, what, name, clear, placeholder }) {
  const { texts } = state.doc;
  const text = token && texts[dict]?.[token];
  const others = text ? Object.keys(text).filter(l => l !== 'US') : [];
  return h('span', { class: 'said-here' }, leaving(field(key, text?.US ?? '', typed => {
    const now = typed.trim();
    if (!now && !clear) { toast('This text is needed.'); return false; }
    edit(`${what}: ${now || 'none'}`, doc => {
      if (!now) return [...drop(doc, token), ...clear(doc)];
      const to = token ?? freeToken(doc);
      return [...write(doc, dict, to, now), ...(token ? [] : name(doc, to))];
    });
    return true;
  }, { area: true, rows: 1, placeholder: placeholder ?? 'Not written yet', 'aria-label': what })),
  token && h('small', { class: 'dim' }, token, others.length > 0 && button(`Also in ${others.join(', ')}`, () => select({ type: 'text', dict, token }, 'texts'), 'bare',
    { title: 'A change here does not change the translations', 'data-key': `${key}-others` })));
}

// ---- the mission

const MISSION = [['intro', 'First dialog', DIALOG, 'intro'], ['objective', 'Objective', SCREEN, 'obj'], ['objective_label', 'Its clock', SCREEN, 'objl']];

export function missionPanel(flow) {
  const { doc } = state;
  const { params } = flow;
  if (flow.recipe !== 'hold') return h('p', { class: 'dim' }, `The studio has no form for the ${flow.recipe} recipe. Ask your agent to change it.`);
  const set = (key, value, what) => edit(`Mission: ${what}`, now => [put(now.flow.params, key, value, 'flow', 'params')]);
  const amount = (key, usual) => field(`flow-${key}`, params[key] == null ? '' : String(params[key]), v => {
    edit(`Mission: ${key} ${v || 'as usual'}`, now => (v ? [put(now.flow.params, key, Number(v), 'flow', 'params')]
      : key in now.flow.params ? [{ op: 'remove', path: pointer('flow', 'params', key) }] : null));
    return true;
  }, { type: 'number', min: 0, step: 1, placeholder: `${usual}`, 'aria-label': key });
  return h('div', { class: 'settings' },
    row('Place to hold', choice('flow-hold_at', params.hold_at ?? '', doc.points.map(p => [p.id, p.label || p.id]), v => set('hold_at', v, `hold ${v}`), { 'aria-label': 'Place to hold' })),
    row('For', timeField('flow-hold_s', params.hold_s, s => set('hold_s', s, `hold for ${clock(s)}`), 'How long to hold', 1)),
    MISSION.map(([key, title, dict, suffix]) => row(title, words(`flow-${key}`, { token: params[key] || `${doc.identity.prefix}_${suffix}`, dict, what: title }))),
    doc.deck.length > 0 && [row('Points to deploy', amount('start_points', 3000)), row('Income', amount('income', 150)),
      row('Deployment hint', words('flow-deploy_hint', { token: params.deploy_hint ?? null, dict: SCREEN, what: 'Deployment hint', placeholder: 'None',
        name: (now, token) => [put(now.flow.params, 'deploy_hint', token, 'flow', 'params')], clear: now => [put(now.flow.params, 'deploy_hint', null, 'flow', 'params')] }))]);
}

// ---- a beat

function waveUnits(b) {
  const units = b.params.units ?? [];
  const side = b.params.side === 'ally' ? 'player' : 'enemy';
  const change = (what, make) => edit(`${titleOf(b)}: ${what}`, doc => {
    const path = beatAt(doc, b.id);
    return path && make(doc, [...path, 'params', 'units']);
  });
  const unitRow = (u, i) => {
    const key = part => `beat-${b.id}-unit-${i}-${part}`;
    const set = (part, value) => change(`${u.unit}, ${part} ${value ?? 'none'}`, (doc, list) => (still(doc, [...list, i], u) ? [put(at(doc, [...list, i]), part, value, ...list, i)] : null));
    return h('li', {}, card(unitOf(u.unit)), h('div', { class: 'who' },
      unitField(key('unit'), u.unit, id => (id ? set('unit', id) : false), { side, 'aria-label': 'Unit' }), about(u.unit, unitOf(u.unit), side),
      h('div', { class: 'with' }, h('label', {}, '×', field(key('count'), String(u.count ?? 1), v => { set('count', Number(v)); return true; },
        { type: 'number', required: true, min: 1, step: 1, 'aria-label': `Count of ${nameOf(u.unit)}` })),
      h('label', {}, 'in', unitField(key('transport'), u.transport ?? '', id => { set('transport', id || null); }, { side, placeholder: 'no transport', 'aria-label': `Transport of ${nameOf(u.unit)}` })))),
    button('✕', () => change(`without ${u.unit}`, (doc, list) => (still(doc, [...list, i], u) ? [{ op: 'remove', path: pointer(...list, i) }] : null)), 'bare',
      { disabled: units.length < 2, title: units.length < 2 ? 'A wave needs a unit' : 'Remove', 'aria-label': `Remove ${nameOf(u.unit)}` }));
  };
  return [h('ul', { class: 'waveunits' }, units.map(unitRow)),
    h('div', { class: 'add' }, unitField(`beat-${b.id}-unit-add`, '', id => {
      if (!id) return false;
      change(`add ${id}`, (doc, list) => [at(doc, list) ? { op: 'add', path: pointer(...list, '-'), value: { unit: id, count: 1, transport: null } }
        : { op: 'add', path: pointer(...list), value: [{ unit: id, count: 1, transport: null }] }]);
      return true;
    }, { side, placeholder: 'Add a unit: type its name', 'aria-label': `Add a unit to ${titleOf(b)}` }))];
}

// The places a wave drives through, in order; none: straight to the place the mission holds.
function route(b) {
  const { doc } = state;
  const stops = b.params.route ?? [];
  const to = (value, what) => setBeat(b, 'route', value, what, 'params');
  const name = id => doc.points.find(p => p.id === id)?.label || id;
  return h('div', { class: 'stops' }, stops.map((id, i) => h('span', { class: 'stop' }, name(id),
    button('✕', () => to(stops.toSpliced(i, 1), `not by ${id}`), 'bare', { 'aria-label': `Take ${name(id)} out of the route`, 'data-key': `beat-${b.id}-stop-${i}` }))),
  choice(`beat-${b.id}-route-add`, '', [['', stops.length ? 'then to…' : `straight to ${name(doc.flow.params.hold_at) ?? 'the place to hold'}`], ...doc.points.filter(p => p.id !== stops.at(-1)).map(p => [p.id, p.label || p.id])],
    v => { if (v) to([...stops, v], `then to ${v}`); }, { 'aria-label': 'Add a place to the route' }));
}

export function beatPanel(b) {
  const { doc } = state;
  const p = b.params;
  const set = (key, value, what) => setBeat(b, key, value, what, 'params');
  const own = {
    wave: () => [
      row('Side', choice(`beat-${b.id}-side`, p.side ?? 'enemy', SIDES, v => set('side', v, v === 'ally' ? 'friendly' : 'enemy'))),
      row('Appears at', choice(`beat-${b.id}-spawn`, p.spawn ?? '', doc.points.map(q => [q.id, q.label || q.id]), v => set('spawn', v, `appears at ${v}`))),
      row('Drives to', route(b)),
      (p.route?.length ?? 0) > 1 && row('Gives up a stop after', timeField(`beat-${b.id}-leg`, p.leg_timeout_s ?? 240, s => set('leg_timeout_s', s, `gives up a stop after ${clock(s)}`), 'Gives up a stop after', 1)),
      row('Message', words(`beat-${b.id}-hint`, { token: p.hint ?? null, dict: SCREEN, what: `${titleOf(b)}, message`, placeholder: 'None',
        name: (now, token) => [put(at(now, [...beatAt(now, b.id), 'params']), 'hint', token, ...beatAt(now, b.id), 'params')],
        clear: now => [put(at(now, [...beatAt(now, b.id), 'params']), 'hint', null, ...beatAt(now, b.id), 'params')] })),
      waveUnits(b)],
    hint: () => row('Text', words(`beat-${b.id}-text`, { token: p.text || null, dict: SCREEN, what: `${titleOf(b)}, text`,
      name: (now, token) => [put(at(now, [...beatAt(now, b.id), 'params']), 'text', token, ...beatAt(now, b.id), 'params')] })),
  }[b.kind];
  return h('div', { class: 'settings' },
    row('Name', field(`beat-${b.id}-label`, b.label, v => { setBeat(b, 'label', v.trim(), `the name ${v.trim() || b.id}`); return true; }, { placeholder: b.id, 'aria-label': 'Name' })),
    row('Starts at', timeField(`beat-${b.id}-at`, b.at_s, s => moveBeat(b, s), 'Starts at')),
    own ? own() : h('p', { class: 'dim' }, `The studio has no form for a beat of the kind ${b.kind}. Ask your agent to change its settings.`),
    h('div', { class: 'btns' }, button(`Remove this ${KINDS[b.kind]?.toLowerCase() ?? 'beat'}`, () => removeBeat(b), '', { 'data-key': `beat-${b.id}-remove` })));
}

// What a beat comes to, in a line of the table.
export function gist(b) {
  if (b.kind === 'hint') return state.doc.texts[SCREEN]?.[b.params.text]?.US ?? b.params.text;
  if (b.kind === 'wave') return (b.params.units ?? []).map(u => `${u.count ?? 1}× ${nameOf(u.unit)}`).join(', ') || 'No units yet';
  return '';
}

export function beatTable({ flow }) {
  const { sel, doc } = state;
  return [flow.beats.length > 0 && h('table', { class: 'beats' }, beatsInOrder({ flow }).map(b => {
    const on = sel?.type === 'beat' && sel.id === b.id;
    const flip = () => select(on ? null : { type: 'beat', id: b.id });
    return h('tbody', { class: on && 'on', 'data-ptr': pointer('flow', 'beats', flow.beats.indexOf(b)) },
      h('tr', {}, h('td', { class: 'when' }, timeField(`row-${b.id}-at`, b.at_s, s => moveBeat(b, s), `When ${titleOf(b)} starts`)),
        h('td', { class: 'what' }, button([h('b', {}, titleOf(b)), h('small', { class: 'dim' }, gist(b))], flip, 'bare', { 'data-key': `row-${b.id}`, 'aria-expanded': String(on) })),
        h('td', { class: 'dim kind' }, kindOf(b)),
        h('td', { class: 'act' }, button(on ? 'Close' : 'Edit', flip, '', { 'data-key': `row-${b.id}-edit` }),
          b.kind === 'wave' && button('On the map', () => select({ type: 'beat', id: b.id }, 'map'), 'bare', { 'data-key': `beat-show-${b.id}` }),
          button('✕', () => removeBeat(b), 'bare', { 'aria-label': `Remove ${titleOf(b)}`, title: 'Remove', 'data-key': `row-${b.id}-remove` }))),
      on && h('tr', { class: 'more' }, h('td', { colspan: 4 }, beatPanel(b))));
  })),
  h('div', { class: 'under' },
    doc.points.length ? h('div', { class: 'add' }, unitField('wave-add', '', id => { if (!id) return false; addWave(id); return true; },
      { side: 'enemy', placeholder: 'Add a wave: type the name of its first unit', 'aria-label': 'Add a wave by its first unit' }))
      : h('p', { class: 'dim' }, 'Add a point on the map first: a wave needs one to appear at.'),
    h('div', { class: 'add' }, field('message-add', '', typed => { if (!typed.trim()) return false; addMessage(typed.trim()); return true; },
      { placeholder: 'Add a message: type what it says', 'aria-label': 'Add a message' })))];
}
