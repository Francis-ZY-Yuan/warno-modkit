// The recipe by hand: what the mission is set to, and its beats (modkit.ops.operation.doc: HoldParams, WaveParams, HintParams). The same
// panels stand on the Implementation page and in the inspector. A text a setting names is written right here, and goes
// into the Operation's dictionaries under its token.
import { h, button, choice, field, row, toast } from './dom.js';
import { edit, select, state } from './store.js';
import { pointer, put } from './patch.js';
import { beatsInOrder, clock } from './doc.js';
import { at, leaving, nextId, still } from './editors.js';
import { unitField } from './combo.js';
import { about, card, nameOf, unitOf } from './units.js';
import { has, t } from './i18n.js';

const DIALOG = 'Scripting/Dialog';
const SCREEN = 'Scripting/Localization';
const SIDES = () => [['enemy', t('side.enemy')], ['ally', t('side.ally')]];
export const kindOf = b => (has(`beat.${b.kind}`) ? t(`beat.${b.kind}`) : b.kind);
export const titleOf = b => b.label || b.id;

// ---- times: 4:30, 1:04:30, or a number of seconds

export function secondsOf(text) {
  const parts = text.trim().split(':');
  if (parts.length > 3 || !parts.every(p => /^\d+$/.test(p)) || parts.slice(1).some(p => Number(p) > 59)) return null;
  return parts.reduce((sum, p) => sum * 60 + Number(p), 0);
}

const timeField = (key, value, commit, label, least = 0) => field(key, value == null ? '' : clock(value), typed => {
  const s = secondsOf(typed);
  if (s === null || s < least) { toast(t('beat.time.bad')); return false; }
  commit(s);
  return true;
}, { required: true, class: 'time', title: t('beat.time'), placeholder: t('beat.time.form'), 'aria-label': label });

// ---- changes

const indexOf = (doc, id) => doc.flow.beats.findIndex(b => b.id === id);
const beatAt = (doc, id) => (indexOf(doc, id) < 0 ? null : ['flow', 'beats', indexOf(doc, id)]);

// Set a member of a beat, or with `of` 'params' one of its settings.
export const setBeat = (b, key, value, what, ...of) => edit(t('edit.value', { what: titleOf(b), value: what }), doc => {
  const path = beatAt(doc, b.id);
  return path && [put(at(doc, [...path, ...of]), key, value, ...path, ...of)];
});
export const moveBeat = (b, at_s) => setBeat(b, 'at_s', at_s, t('edit.beat.at', { at: clock(at_s) }));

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
  edit(t('remove.named', { name: titleOf(b) }), doc => {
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
  const value = { id, kind: 'wave', at_s: next(doc), label: t('wave.label', { n: id.slice(4) }), params: { units: [{ unit, count: 1, transport: null }], spawn, route: [], side: 'enemy', hint: null } };
  edit(t('wave.add', { n: id.slice(4) }), () => [{ op: 'add', path: '/flow/beats/-', value }]);
  select({ type: 'beat', id });
}

function addMessage(text) {
  const { doc } = state;
  const id = nextId(doc.flow.beats, 'hint');
  const token = freeToken(doc);
  const value = { id, kind: 'hint', at_s: next(doc), label: t('message.label', { n: id.slice(4) }), params: { text: token } };
  edit(t('message.add.what', { text }), now => [...write(now, SCREEN, token, text), { op: 'add', path: '/flow/beats/-', value }]);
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
    if (!now && !clear) { toast(t('words.needed')); return false; }
    edit(now ? t('edit.value', { what, value: now }) : t('edit.cleared', { what }), doc => {
      if (!now) return [...drop(doc, token), ...clear(doc)];
      const to = token ?? freeToken(doc);
      return [...write(doc, dict, to, now), ...(token ? [] : name(doc, to))];
    });
    return true;
  }, { area: true, rows: 1, placeholder: placeholder ?? t('words.unwritten'), 'aria-label': what })),
  token && h('small', { class: 'dim' }, token, others.length > 0 && button(t('words.alsoIn', { languages: others.join(', ') }), () => select({ type: 'text', dict, token }, 'texts'), 'bare',
    { title: t('words.alsoIn.help'), 'data-key': `${key}-others` })));
}

// ---- the mission

const MISSION = () => [['intro', t('mission.intro'), DIALOG, 'intro'], ['objective', t('objective'), SCREEN, 'obj'], ['objective_label', t('mission.clock'), SCREEN, 'objl']];

export function missionPanel(flow) {
  const { doc } = state;
  const { params } = flow;
  if (flow.recipe !== 'hold') return h('p', { class: 'dim' }, t('mission.noForm', { recipe: flow.recipe }));
  const set = (key, value, what) => edit(t('edit.value', { what: t('mission'), value: what }), now => [put(now.flow.params, key, value, 'flow', 'params')]);
  const amount = (key, usual) => field(`flow-${key}`, params[key] == null ? '' : String(params[key]), v => {
    edit(v ? t('edit.value', { what: t(`mission.${key}`), value: v }) : t('edit.usual', { what: t(`mission.${key}`) }), now => (v ? [put(now.flow.params, key, Number(v), 'flow', 'params')]
      : key in now.flow.params ? [{ op: 'remove', path: pointer('flow', 'params', key) }] : null));
    return true;
  }, { type: 'number', min: 0, step: 1, placeholder: `${usual}`, 'aria-label': t(`mission.${key}`) });
  return h('div', { class: 'settings' },
    row(t('mission.place'), choice('flow-hold_at', params.hold_at ?? '', doc.points.map(p => [p.id, p.label || p.id]), v => set('hold_at', v, t('edit.hold', { place: v })), { 'aria-label': t('mission.place') })),
    row(t('mission.for'), timeField('flow-hold_s', params.hold_s, s => set('hold_s', s, t('edit.holdFor', { time: clock(s) })), t('mission.howLong'), 1)),
    MISSION().map(([key, title, dict, suffix]) => row(title, words(`flow-${key}`, { token: params[key] || `${doc.identity.prefix}_${suffix}`, dict, what: title }))),
    doc.deck.length > 0 && [row(t('mission.start_points'), amount('start_points', 3000)), row(t('mission.income'), amount('income', 150)),
      row(t('mission.hint'), words('flow-deploy_hint', { token: params.deploy_hint ?? null, dict: SCREEN, what: t('mission.hint'), placeholder: t('none.short'),
        name: (now, token) => [put(now.flow.params, 'deploy_hint', token, 'flow', 'params')], clear: now => [put(now.flow.params, 'deploy_hint', null, 'flow', 'params')] }))]);
}

// ---- a beat

function waveUnits(b) {
  const units = b.params.units ?? [];
  const side = b.params.side === 'ally' ? 'player' : 'enemy';
  const change = (what, make) => edit(t('edit.value', { what: titleOf(b), value: what }), doc => {
    const path = beatAt(doc, b.id);
    return path && make(doc, [...path, 'params', 'units']);
  });
  const unitRow = (u, i) => {
    const key = part => `beat-${b.id}-unit-${i}-${part}`;
    const set = (part, value) => change(t(`edit.row.${part}`, { unit: u.unit, value: value ?? t('none.short') }), (doc, list) => (still(doc, [...list, i], u) ? [put(at(doc, [...list, i]), part, value, ...list, i)] : null));
    return h('li', {}, card(unitOf(u.unit)), h('div', { class: 'who' },
      unitField(key('unit'), u.unit, id => (id ? set('unit', id) : false), { side, 'aria-label': t('unit') }), about(u.unit, unitOf(u.unit), side),
      h('div', { class: 'with' }, h('label', {}, '×', field(key('count'), String(u.count ?? 1), v => { set('count', Number(v)); return true; },
        { type: 'number', required: true, min: 1, step: 1, 'aria-label': t('count.of', { name: nameOf(u.unit) }) })),
      h('label', {}, t('wave.in'), unitField(key('transport'), u.transport ?? '', id => { set('transport', id || null); }, { side, carries: u.unit, placeholder: t('wave.noTransport'), 'aria-label': t('transport.of', { name: nameOf(u.unit) }) })))),
    button('✕', () => change(t('edit.without', { unit: u.unit }), (doc, list) => (still(doc, [...list, i], u) ? [{ op: 'remove', path: pointer(...list, i) }] : null)), 'bare',
      { disabled: units.length < 2, title: units.length < 2 ? t('wave.needsUnit') : t('remove'), 'aria-label': t('remove.named', { name: nameOf(u.unit) }) }));
  };
  return [h('ul', { class: 'waveunits' }, units.map(unitRow)),
    h('div', { class: 'add' }, unitField(`beat-${b.id}-unit-add`, '', id => {
      if (!id) return false;
      change(t('edit.with', { unit: id }), (doc, list) => [at(doc, list) ? { op: 'add', path: pointer(...list, '-'), value: { unit: id, count: 1, transport: null } }
        : { op: 'add', path: pointer(...list), value: [{ unit: id, count: 1, transport: null }] }]);
      return true;
    }, { side, placeholder: t('unit.add'), 'aria-label': t('unit.addTo', { where: titleOf(b) }) }))];
}

// The places a wave drives through, in order; none: straight to the place the mission holds.
function route(b) {
  const { doc } = state;
  const stops = b.params.route ?? [];
  const to = (value, what) => setBeat(b, 'route', value, what, 'params');
  const name = id => doc.points.find(p => p.id === id)?.label || id;
  return h('div', { class: 'stops' }, stops.map((id, i) => h('span', { class: 'stop' }, name(id),
    button('✕', () => to(stops.toSpliced(i, 1), t('edit.route.less', { place: id })), 'bare', { 'aria-label': t('route.takeOut', { place: name(id) }), 'data-key': `beat-${b.id}-stop-${i}` }))),
  choice(`beat-${b.id}-route-add`, '', [['', stops.length ? t('route.then') : t('route.straight', { place: name(doc.flow.params.hold_at) ?? t('mission.place') })], ...doc.points.filter(p => p.id !== stops.at(-1)).map(p => [p.id, p.label || p.id])],
    v => { if (v) to([...stops, v], t('edit.route.more', { place: v })); }, { 'aria-label': t('route.add') }));
}

export function beatPanel(b) {
  const { doc } = state;
  const p = b.params;
  const set = (key, value, what) => setBeat(b, key, value, what, 'params');
  const own = {
    wave: () => [
      row(t('side'), choice(`beat-${b.id}-side`, p.side ?? 'enemy', SIDES(), v => set('side', v, t(`side.${v}`)))),
      row(t('wave.at'), choice(`beat-${b.id}-spawn`, p.spawn ?? '', doc.points.map(q => [q.id, q.label || q.id]), v => set('spawn', v, t('edit.wave.at', { place: v })))),
      row(t('wave.to'), route(b)),
      (p.route?.length ?? 0) > 1 && row(t('wave.leg'), timeField(`beat-${b.id}-leg`, p.leg_timeout_s ?? 240, s => set('leg_timeout_s', s, t('edit.wave.leg', { time: clock(s) })), t('wave.leg'), 1)),
      row(t('beat.hint'), words(`beat-${b.id}-hint`, { token: p.hint ?? null, dict: SCREEN, what: t('what.beat.message', { name: titleOf(b) }), placeholder: t('none.short'),
        name: (now, token) => [put(at(now, [...beatAt(now, b.id), 'params']), 'hint', token, ...beatAt(now, b.id), 'params')],
        clear: now => [put(at(now, [...beatAt(now, b.id), 'params']), 'hint', null, ...beatAt(now, b.id), 'params')] })),
      waveUnits(b)],
    hint: () => row(t('text'), words(`beat-${b.id}-text`, { token: p.text || null, dict: SCREEN, what: t('what.beat.text', { name: titleOf(b) }),
      name: (now, token) => [put(at(now, [...beatAt(now, b.id), 'params']), 'text', token, ...beatAt(now, b.id), 'params')] })),
  }[b.kind];
  return h('div', { class: 'settings' },
    row(t('name'), field(`beat-${b.id}-label`, b.label, v => { setBeat(b, 'label', v.trim(), t('edit.named', { name: v.trim() || b.id })); return true; }, { placeholder: b.id, 'aria-label': t('name') })),
    row(t('beat.starts'), timeField(`beat-${b.id}-at`, b.at_s, s => moveBeat(b, s), t('beat.starts'))),
    own ? own() : h('p', { class: 'dim' }, t('beat.noForm', { kind: b.kind })),
    h('div', { class: 'btns' }, button(b.kind === 'wave' ? t('wave.remove') : b.kind === 'hint' ? t('message.remove') : t('beat.remove'), () => removeBeat(b), '', { 'data-key': `beat-${b.id}-remove` })));
}

// What a beat comes to, in a line of the table.
export function gist(b) {
  if (b.kind === 'hint') return state.doc.texts[SCREEN]?.[b.params.text]?.US ?? b.params.text;
  if (b.kind === 'wave') return (b.params.units ?? []).map(u => `${u.count ?? 1}× ${nameOf(u.unit)}`).join(', ') || t('wave.empty');
  return '';
}

export function beatTable({ flow }) {
  const { sel, doc } = state;
  return [flow.beats.length > 0 && h('table', { class: 'beats' }, beatsInOrder({ flow }).map(b => {
    const on = sel?.type === 'beat' && sel.id === b.id;
    const flip = () => select(on ? null : { type: 'beat', id: b.id });
    return h('tbody', { class: on && 'on', 'data-ptr': pointer('flow', 'beats', flow.beats.indexOf(b)) },
      h('tr', {}, h('td', { class: 'when' }, timeField(`row-${b.id}-at`, b.at_s, s => moveBeat(b, s), t('beat.when', { name: titleOf(b) }))),
        h('td', { class: 'what' }, button([h('b', {}, titleOf(b)), h('small', { class: 'dim' }, gist(b))], flip, 'bare', { 'data-key': `row-${b.id}`, 'aria-expanded': String(on) })),
        h('td', { class: 'dim kind' }, kindOf(b)),
        h('td', { class: 'act' }, button(on ? t('close') : t('edit'), flip, '', { 'data-key': `row-${b.id}-edit` }),
          b.kind === 'wave' && button(t('onMap'), () => select({ type: 'beat', id: b.id }, 'map'), 'bare', { 'data-key': `beat-show-${b.id}` }),
          button('✕', () => removeBeat(b), 'bare', { 'aria-label': t('remove.named', { name: titleOf(b) }), title: t('remove'), 'data-key': `row-${b.id}-remove` }))),
      on && h('tr', { class: 'more' }, h('td', { colspan: 4 }, beatPanel(b))));
  })),
  h('div', { class: 'under' },
    doc.points.length ? h('div', { class: 'add' }, unitField('wave-add', '', id => { if (!id) return false; addWave(id); return true; },
      { side: 'enemy', placeholder: t('wave.add.help'), 'aria-label': t('wave.add.label') }))
      : h('p', { class: 'dim' }, t('wave.needsPoint')),
    h('div', { class: 'add' }, field('message-add', '', typed => { if (!typed.trim()) return false; addMessage(typed.trim()); return true; },
      { placeholder: t('message.add.help'), 'aria-label': t('message.add') })))];
}
