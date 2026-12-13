// The inspector: what is selected, to edit.
import { h, button, choice, field, refresh, row, toast } from './dom.js';
import * as api from './api.js';
import { state, select, edit, change } from './store.js';
import { pointer } from './patch.js';
import { rename, setMember, uses, SIDES } from './doc.js';
import { addCorner, removeCorner, removeItemAsked, setCut } from './map.js';
import { markPanel } from './plan.js';
import { beatPanel, kindOf, missionPanel, titleOf } from './beats.js';
import { arrivalPanel, arrivalsOf } from './arrivals.js';
import { boxOf, cutLimits, isBox, sized, wholeArea } from './boxes.js';

function renamer(type, item) {
  return field(`id-${item.id}`, item.id, typed => {
    const to = typed.trim();
    if (!to || to === item.id) return false;
    if ([...state.doc.points, ...state.doc.zones].some(x => x.id === to)) { toast(`${to} is already taken.`); return false; }
    edit(`Rename ${type} ${item.id} to ${to}`, doc => rename(doc, `${type}s`, item.id, to));
    if (state.sel?.type === type && state.sel.id === item.id) select({ ...state.sel, id: to });
    return true;
  }, { spellcheck: 'false' });
}

const number = (key, value, commit, props) =>
  field(key, String(value), typed => commit(Number(typed)), { type: 'number', required: true, min: 0, step: 1, ...props });

// An [x, y] pair as two number fields.
const position = (key, at, commit) => h('span', { class: 'pair' }, ['x', 'y'].map((name, i) =>
  number(`${key}-${name}`, at[i], v => commit(at.with(i, v)), { step: 'any', 'aria-label': name })));

function usedBy(id) {
  const found = uses(state.doc, id);
  return [h('h5', {}, 'Used by'), found.length
    ? found.map(u => button(u.what, () => select(u.sel, u.tab), 'beat'))
    : h('p', { class: 'dim' }, 'Nothing yet')];
}

function renameOp(typed) {
  const name = typed.trim();
  if (!name) return false;
  change(opId => api.renameOp(opId, name));   // the server also renames the menu texts that read as the old name
  return true;
}

const counted = (list, name) => `${list.length} ${name}${list.length === 1 ? '' : 's'}`;
const PANELS = {
  mark: markPanel,
  arrival: arrivalPanel,
  point(p) {
    const set = (key, message) => v => edit(message, d => setMember(d, 'points', p.id, key, v));
    return [h('h5', {}, 'Point'),
      row('Name', renamer('point', p)),
      row('Label', field(`label-${p.id}`, p.label, set('label', `Label point ${p.id}`))),
      row('Position', position(`at-${p.id}`, p.at, set('at', `Move point ${p.id}`))),
      h('div', { class: 'btns' }, button('Delete point', () => removeItemAsked('point', p.id))),
      usedBy(p.id)];
  },
  zone(z) {
    const set = key => v => edit(`Set the ${key} of zone ${z.id} to ${v}`, d => setMember(d, 'zones', z.id, key, v));
    const { corner } = state.sel;
    return [h('h5', {}, 'Zone'),
      row('Name', renamer('zone', z)),
      row('Label', field(`label-${z.id}`, z.label ?? '', set('label'))),
      row('Kind', choice(`kind-${z.id}`, z.kind, ['deploy', 'command'], set('kind'))),
      row('Side', choice(`side-${z.id}`, z.side, SIDES, set('side'))),
      row('Points', number(`points-${z.id}`, z.points ?? 0, set('points'))),
      row('Size', sized(boxOf(z.ring))),
      row('Corners', `${z.ring.length}${corner != null ? `, corner ${corner + 1} selected` : ''}`),
      h('p', { class: 'dim' }, `On the map, the arrow keys move it${isBox(z.ring) ? ', and with Ctrl they resize it' : ''}. Shift goes farther.`),
      h('div', { class: 'btns' },
        corner != null && button('Delete corner', () => removeCorner(z.id, corner), '', { disabled: z.ring.length <= 3 }),
        isBox(z.ring) && button('Add a corner', () => addCorner(z.id)),
        button('Delete zone', () => removeItemAsked('zone', z.id))),
      usedBy(z.id)];
  },
  cut(box) {
    const at = box ?? wholeArea();
    return [h('h5', {}, 'Playable area'),
      row('Area', box ? 'A part of the map' : 'The whole map'), row('Size', sized(at)),
      row('Top left', `x ${Math.round(at[0])}, y ${Math.round(at[1])}`),
      h('p', { class: 'dim' }, 'Drag its handles on the map. Only some areas can be cut out of a map, so it takes the nearest of those. Zones and points left outside stay where they are, and the checks name them.'),
      cutLimits() && h('p', { class: 'caution' }, cutLimits()),
      box && h('div', { class: 'btns' }, button('Play on the whole map', () => setCut(null)))];
  },
  // The Implementation page has the same panels in its own rows.
  beat: b => [h('h5', {}, kindOf(b)), state.tab === 'implementation' ? h('p', { class: 'dim' }, `${titleOf(b)} is open on the page.`) : beatPanel(b)],
  flow: flow => [h('h5', {}, 'Mission'), state.tab === 'implementation' ? h('p', { class: 'dim' }, 'Its settings are on the page.') : missionPanel(flow)],
  operation: ({ identity, map, zones, points }) => [h('h5', {}, 'Operation'),
    row('Name', field('op-name', identity.name, renameOp)), row('Scenario', identity.scenario), row('Map', map.stock),
    row('Playable area', map.cut ? sized(map.cut) : 'The whole map'),
    row('On the map', `${counted(zones, 'zone')}, ${counted(points, 'point')}`),
    h('p', { class: 'dim' }, 'Select a zone, a point or a mark to edit it.')],
};

export function drawInspector(el) {
  const { sel, doc } = state;
  if (sel?.type === 'cut') {
    el.dataset.ptr = '/map/cut';
    refresh(el, PANELS.cut(doc.map.cut));
    return;
  }
  const list = { point: doc.points, zone: doc.zones, mark: doc.marks, arrival: arrivalsOf(doc), beat: doc.flow.beats }[sel?.type];
  const item = sel?.type === 'flow' ? doc.flow : list?.find(x => x.id === sel.id);
  el.dataset.ptr = !item ? '' : sel.type === 'flow' ? '/flow'
    : pointer(...(sel.type === 'beat' ? ['flow', 'beats'] : [`${sel.type}s`]), list.indexOf(item));
  refresh(el, item ? PANELS[sel.type](item) : PANELS.operation(doc));
}
