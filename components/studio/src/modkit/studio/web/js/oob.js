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
  const change = (at, value, what) => edit(`${name}: ${what}`, doc => {
    const now = list.reduce((node, key) => node?.[key], doc)?.[i];
    return JSON.stringify(now) === JSON.stringify(unit) ? [{ op: 'replace', path: pointer(...path), value: [now[0], now[1], now[2] ?? '', ...now.slice(3)].with(at, value) }] : null;
  });
  const put = (k, id) => change(2, (id ? ids.with(k, id) : ids.toSpliced(k, 1)).join(BETWEEN), id ? `the unit ${id}` : `without the unit ${ids[k]}`);
  return h('tr', { 'data-ptr': pointer(...path) },
    h('td', { class: 'unit' }, h('div', {}, card(unitOf(ids[0])), h('div', { class: 'who' },
      field(`${path.join('/')}/name`, name, typed => { if (emptied(typed.trim())) return false; change(1, typed.trim(), `the name ${typed.trim()}`); return true; },
        { class: 'name', 'aria-label': 'Name in the order of battle' }), ids.map(id => about(id, unitOf(id), side))))),
    h('td', { class: 'num' }, field(`${path.join('/')}/count`, String(count), v => { change(0, Number(v), `count ${v}`); return true; },
      { type: 'number', required: true, min: 0, step: 1, 'aria-label': `Count of ${name}` })),
    h('td', { class: 'behind' }, (ids.length ? ids : ['']).map((id, k) =>
      unitField(`${path.join('/')}/unit/${k}`, id, to => { if (to || id) put(k, to); return Boolean(to || id); }, { side, placeholder: 'Which unit of the game', 'aria-label': `Unit of the game for ${name}` }))),
    h('td', { class: 'act' }, movers(list, i, rows, name), remove(path, unit, name)));
}

function group(list, k, groups, side) {
  const g = groups[k];
  const path = [...list, k];
  const units = g.units ?? [];
  const text = (key, says, props) => words([...path, key], g[key] ?? '', `${g.name}, ${says}`, { row: g, ...props });
  return h('section', { class: 'group', 'data-ptr': pointer(...path) },
    h('div', { class: 'grouphead' }, text('name', 'name', { refuse: emptied, class: 'name' }), text('when', 'when it comes', { placeholder: 'When it comes' }),
      h('span', {}, movers(list, k, groups, g.name), remove(path, g, `the group ${g.name}`))),
    text('note', 'note', { placeholder: 'A note' }),
    units.length > 0 && h('table', { class: 'units' }, h('tr', {}, ['Unit', 'Count', 'In the game', ''].map(t => h('th', {}, t))), units.map((_, i) => unitRow([...path, 'units'], i, units, side))),
    h('div', { class: 'add' }, unitField(`${path.join('/')}/add`, '', id => {
      if (!id) return false;
      add([...path, 'units'], [1, nameOf(id), id], `Add ${id} to ${g.name}`);
      return true;
    }, { side, placeholder: 'Add a unit: type its name', 'aria-label': `Add a unit to ${g.name}` })));
}

export function drawOob(doc) {
  const forces = forcesOf(doc);
  if (!forces.length) {
    const side = (name, title) => ({ title, ...(styleOfSide(doc, name) && { style: styleOfSide(doc, name) }), groups: [] });
    return [h('p', { class: 'dim' }, 'No order of battle yet. It says which units each side has and when they come, for the authoring page and for whoever writes the code.'),
      h('div', { class: 'btns' }, button('Start an order of battle', () => add(['page', 'sections'], { heading: 'Order of battle', oob: [side('player', 'Player'), side('enemy', 'Enemy')] },
        'Start the order of battle'), '', { 'data-key': 'oob-start' }))];
  }
  return forces.map(({ force, all, list, k }) => {
    const path = [...list, k];
    const groups = force.groups ?? [];
    const side = sideOfStyle(doc, force.style) ?? 'player';
    return h('section', { class: 'oob', 'data-ptr': pointer(...path) },
      h('div', { class: 'grouphead force' }, words([...path, 'title'], force.title, `${force.title}, title`, { row: force, refuse: emptied, class: 'name' }),
        h('span', {}, movers(list, k, all, force.title), remove(path, force, `the force ${force.title}`))),
      groups.map((_, i) => group([...path, 'groups'], i, groups, side)),
      adder(`${path.join('/')}/group-add`, 'Add a group: type its name', name => add([...path, 'groups'], { name, when: '', note: '', units: [] }, `Add the group ${name}`)));
  });
}
