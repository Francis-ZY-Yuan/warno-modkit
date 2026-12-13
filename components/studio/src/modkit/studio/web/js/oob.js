// The order of battle of the design (page.sections, Contract 5): what its authoring page shows of each side's forces, by
// hand. A force has groups, and a group has units: [count, name, the ids behind it]. An Operation written as code has its
// forces in the package; here it is what the modder wants them to be.
import { h, button, field } from './dom.js';
import { edit } from './store.js';
import { pointer } from './patch.js';
import { add, adder, movers, remove, set, words } from './editors.js';
import { unitField } from './combo.js';
import { about, card, nameOf, unitOf } from './units.js';
import { sideOfStyle, styleOfSide } from './marks.js';
import { t } from './i18n.js';

const BETWEEN = ' · ';   // how the authoring page's format parts several ids of one row
const idsOf = unit => String(unit[2] ?? '').split(BETWEEN).filter(Boolean);
const emptied = value => !value;   // a name that was emptied is refused: the authoring page needs one

// The forces there are, each with its path. Sections may have any other content, which stays as it is.
const forcesOf = doc => (doc.page?.sections ?? []).flatMap((s, i) => (Array.isArray(s.oob) ? s.oob : []).map((force, k, all) =>
  ({ force, all, list: ['page', 'sections', i, 'oob'], k })));
export const hasOob = doc => forcesOf(doc).length > 0;

function unitRow(list, i, rows, side) {
  const unit = rows[i];
  const [count, name] = unit;
  const ids = idsOf(unit);
  const path = [...list, i];
  const change = (at, value, what) => edit(t('edit.value', { what: name, value: what }), doc => {
    const now = list.reduce((node, key) => node?.[key], doc)?.[i];
    return JSON.stringify(now) === JSON.stringify(unit) ? [{ op: 'replace', path: pointer(...path), value: [now[0], now[1], now[2] ?? '', ...now.slice(3)].with(at, value) }] : null;
  });
  const put = (k, id) => change(2, (id ? ids.with(k, id) : ids.toSpliced(k, 1)).join(BETWEEN), id ? t('edit.oob.unit', { unit: id }) : t('edit.without', { unit: ids[k] }));
  return h('tr', { 'data-ptr': pointer(...path) },
    h('td', { class: 'unit' }, h('div', {}, card(unitOf(ids[0])), h('div', { class: 'who' },
      field(`${path.join('/')}/name`, name, typed => { if (emptied(typed.trim())) return false; change(1, typed.trim(), t('edit.named', { name: typed.trim() })); return true; },
        { class: t('part.name'), 'aria-label': t('oob.name') }), ids.map(id => about(id, unitOf(id), side))))),
    h('td', { class: 'num' }, field(`${path.join('/')}/count`, String(count), v => { change(0, Number(v), t('edit.oob.count', { count: v })); return true; },
      { type: 'number', required: true, min: 0, step: 1, 'aria-label': t('count.of', { name }) })),
    h('td', { class: 'behind' }, (ids.length ? ids : ['']).map((id, k) =>
      unitField(`${path.join('/')}/unit/${k}`, id, to => { if (to || id) put(k, to); return Boolean(to || id); }, { side, placeholder: t('oob.unit'), 'aria-label': t('oob.unit.of', { name }) }))),
    h('td', { class: 'act' }, movers(list, i, rows, name), remove(path, unit, name)));
}

function group(list, k, groups, side) {
  const g = groups[k];
  const path = [...list, k];
  const units = g.units ?? [];
  const text = (key, says, props) => words([...path, key], g[key] ?? '', t('what.part', { name: g.name, part: says }), { row: g, ...props });
  return h('section', { class: 'group', 'data-ptr': pointer(...path) },
    h('div', { class: 'grouphead' }, text(t('part.name'), t('part.name'), { refuse: emptied, class: t('part.name') }), text('when', t('oob.when.part'), { placeholder: t('oob.when') }),
      h('span', {}, movers(list, k, groups, g.name), remove(path, g, t('what.group', { name: g.name })))),
    text(t('part.note'), t('part.note'), { placeholder: t('oob.note') }),
    units.length > 0 && h('table', { class: 'units' }, h('tr', {}, [t('unit'), t('count'), t('oob.inGame'), ''].map(t => h('th', {}, t))), units.map((_, i) => unitRow([...path, 'units'], i, units, side))),
    h('div', { class: 'add' }, unitField(`${path.join('/')}/add`, '', id => {
      if (!id) return false;
      add([...path, 'units'], [1, nameOf(id), id], t('add.to', { name: id, where: g.name }));
      return true;
    }, { side, placeholder: t('unit.add'), 'aria-label': t('unit.addTo', { where: g.name }) })));
}

export function drawOob(doc) {
  const forces = forcesOf(doc);
  if (!forces.length) {
    const side = (name, title) => ({ title, ...(styleOfSide(doc, name) && { style: styleOfSide(doc, name) }), groups: [] });
    return [h('p', { class: 'dim' }, t('oob.none')),
      h('div', { class: 'btns' }, button(t('oob.start'), () => add(['page', 'sections'], { heading: t('oob.heading'), oob: [side('player', t('side.player')), side('enemy', t('side.enemy'))] },
        t('edit.oob.start')), '', { 'data-key': 'oob-start' }))];
  }
  return forces.map(({ force, all, list, k }) => {
    const path = [...list, k];
    const groups = force.groups ?? [];
    const side = sideOfStyle(doc, force.style) ?? 'player';
    return h('section', { class: 'oob', 'data-ptr': pointer(...path) },
      h('div', { class: 'grouphead force' }, words([...path, 'title'], force.title, t('what.part', { name: force.title, part: t('part.title') }), { row: force, refuse: emptied, class: t('part.name') }),
        h('span', {}, movers(list, k, all, force.title), remove(path, force, t('what.force', { name: force.title })))),
      groups.map((_, i) => group([...path, 'groups'], i, groups, side)),
      adder(`${path.join('/')}/group-add`, t('oob.group.add'), name => add([...path, 'groups'], { name, when: '', note: '', units: [] }, t('edit.oob.group', { name }))));
  });
}
