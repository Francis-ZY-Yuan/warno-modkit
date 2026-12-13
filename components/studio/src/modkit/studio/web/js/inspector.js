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
import { boxOf, isBox, placed, sized, wholeArea } from './boxes.js';
import { t } from './i18n.js';

function renamer(type, item) {
  return field(`id-${item.id}`, item.id, typed => {
    const to = typed.trim();
    if (!to || to === item.id) return false;
    if ([...state.doc.points, ...state.doc.zones].some(x => x.id === to)) { toast(t('taken', { id: to })); return false; }
    edit(t(`edit.${type}.rename`, { from: item.id, to }), doc => rename(doc, `${type}s`, item.id, to));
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
  return [h('h5', {}, t('usedBy')), found.length
    ? found.map(u => button(u.what, () => select(u.sel, u.tab), 'beat'))
    : h('p', { class: 'dim' }, t('usedBy.none'))];
}

function renameOp(typed) {
  const name = typed.trim();
  if (!name) return false;
  change(opId => api.renameOp(opId, name));   // the server also renames the menu texts that read as the old name
  return true;
}


const PANELS = {
  mark: markPanel,
  arrival: arrivalPanel,
  point(p) {
    const set = (key, message) => v => edit(message, d => setMember(d, 'points', p.id, key, v));
    return [h('h5', {}, t('point')),
      row(t('name'), renamer('point', p)),
      row(t('label'), field(`label-${p.id}`, p.label, set('label', t('edit.point.label', { id: p.id })))),
      row(t('position'), position(`at-${p.id}`, p.at, set('at', t('edit.point.move', { id: p.id })))),
      h('div', { class: 'btns' }, button(t('point.delete'), () => removeItemAsked('point', p.id))),
      usedBy(p.id)];
  },
  zone(z) {
    const set = key => v => edit(t('edit.zone.set', { what: t(`zone.${key}`), id: z.id, value: v }), d => setMember(d, 'zones', z.id, key, v));
    const { corner } = state.sel;
    return [h('h5', {}, t('zone')),
      row(t('name'), renamer('zone', z)),
      row(t('label'), field(`label-${z.id}`, z.label ?? '', set('label'))),
      row(t('kind'), choice(`kind-${z.id}`, z.kind, [['deploy', t('zone.deploy')], ['command', t('zone.command')]], set('kind'))),
      row(t('side'), choice(`side-${z.id}`, z.side, SIDES.map(x => [x, t(`side.${x}`)]), set('side'))),
      row(t('zone.worth'), number(`points-${z.id}`, z.points ?? 0, set('points'))),
      row(t('size'), sized(boxOf(z.ring))),
      row(t('corners'), corner != null ? t('corners.selected', { all: z.ring.length, corner: corner + 1 }) : String(z.ring.length)),
      h('p', { class: 'dim' }, isBox(z.ring) ? t('zone.keys.box') : t('zone.keys')),
      h('div', { class: 'btns' },
        corner != null && button(t('corner.delete'), () => removeCorner(z.id, corner), '', { disabled: z.ring.length <= 3 }),
        isBox(z.ring) && button(t('corner.add'), () => addCorner(z.id)),
        button(t('zone.delete'), () => removeItemAsked('zone', z.id))),
      usedBy(z.id)];
  },
  cut(box) {
    const at = box ?? wholeArea();
    return [h('h5', {}, t('cut')),
      row(t('area'), box ? t('area.part') : t('wholeMap')), row(t('size'), sized(at)),
      row(t('area.topLeft'), placed(at)),
      h('p', { class: 'dim' }, t('area.help')),
      box && h('div', { class: 'btns' }, button(t('area.whole'), () => setCut(null)))];
  },
  // The Implementation page has the same panels in its own rows.
  beat: b => [h('h5', {}, kindOf(b)), state.tab === 'implementation' ? h('p', { class: 'dim' }, t('beat.onPage', { name: titleOf(b) })) : beatPanel(b)],
  flow: flow => [h('h5', {}, t('mission')), state.tab === 'implementation' ? h('p', { class: 'dim' }, t('mission.onPage')) : missionPanel(flow)],
  operation: ({ identity, map, zones, points }) => [h('h5', {}, t('operation')),
    row(t('name'), field('op-name', identity.name, renameOp)), row(t('scenario'), identity.scenario), row(t('map'), map.stock),
    row(t('cut'), map.cut ? sized(map.cut) : t('wholeMap')),
    row(t('onMap.has'), `${t('count.zones', { n: zones.length })}${t('comma')}${t('count.points', { n: points.length })}`),
    h('p', { class: 'dim' }, t('inspector.select'))],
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
