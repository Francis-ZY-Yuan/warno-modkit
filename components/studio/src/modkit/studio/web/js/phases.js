// Phases and objectives: the battle as a table, phase by phase, then what the player is asked to do, how it ends, how
// hard it is and what it pays. What the design's checks say is shown on the row it is about.
import { h, button, choice, field, refresh, toast } from './dom.js';
import { state, edit, update } from './store.js';
import { pointer, put } from './patch.js';
import { add, adder, at, moved, movers, nextId, remove, sentences, set, words } from './editors.js';
import { hasDesign, oldStudio, stepOf } from './route.js';

// ---- advice: the findings about a place in the document, or anything in it

const findings = () => stepOf('phases')?.problems ?? [];
// A field written since the server last answered no longer lacks what the finding says.
const settledSince = f => /\/(ends_when|deadline)$/.test(f.where ?? '') && Boolean(at(state.doc, f.where.slice(1).split('/')));
const about = (...path) => findings().filter(f => !settledSince(f) && `${f.where}/`.startsWith(`${pointer(...path)}/`));
const advice = found => found.length > 0 && h('ul', { class: 'advice' }, found.map(f => h('li', {}, f.message)));

// ---- the phases

const titled = p => `phase ${p.name || p.id}`;

// Objectives and marks name a phase by its id. These steps give every one that names `id` its new phases, or with no new
// phase left takes away a mark that was shown in this one only: a mark without phases shows in all of them.
function inTheOthers(doc, id, next) {
  return ['objectives', 'marks'].flatMap(list => doc[list].map((row, k) => ({ row, k })).filter(x => x.row.phases.includes(id)).reverse().map(({ row, k }) => {
    const phases = next(row.phases);
    return list === 'marks' && !phases.length ? { op: 'remove', path: pointer(list, k) } : { op: 'replace', path: pointer(list, k, 'phases'), value: phases };
  }));
}
const alone = (doc, i, id) => !doc.phases.some((x, n) => n !== i && x.id === id);   // no other phase has the id

function removePhase(i, p) {
  const only = state.doc.marks.filter(m => m.phases.length === 1 && m.phases[0] === p.id).length;
  if (only && !confirm(`Remove ${titled(p)}? On the map, ${only === 1 ? 'one mark is' : `${only} marks are`} shown in this phase only, and will be removed with it. The history keeps them.`)) return;
  edit(`Remove ${titled(p)}`, doc => {
    if (doc.phases[i]?.id !== p.id) return null;
    return [{ op: 'remove', path: pointer('phases', i) }, ...(alone(doc, i, p.id) ? [
      ...inTheOthers(doc, p.id, phases => phases.filter(x => x !== p.id)),
      ...(doc.start_phase === p.id ? [put(doc, 'start_phase', '')] : [])] : [])];
  });
}

function renumber(i, p, typed) {
  const id = typed.trim();
  if (!id) return false;
  if (!alone(state.doc, i, id)) { toast(`There is a phase ${id} already.`); return false; }
  edit(`${titled(p)} has the id ${id}`.replace(/^p/, 'P'), doc => {
    if (doc.phases[i]?.id !== p.id) return null;
    return [put(doc.phases[i], 'id', id, 'phases', i), ...(alone(doc, i, p.id) ? [
      ...inTheOthers(doc, p.id, phases => phases.map(x => (x === p.id ? id : x))),
      ...(doc.start_phase === p.id ? [put(doc, 'start_phase', id)] : [])] : [])];
  });
  return true;
}

const unfolded = new Set();   // the phases whose details are in sight, over a redraw
const chosen = p => state.sel?.type === 'phase' && state.sel.id === p.id;

function phaseRows(p, i, rows) {
  const path = key => ['phases', i, key];
  const cell = (key, name, placeholder) => h('td', { 'data-label': name, class: key },
    words(path(key), p[key], `Phase ${p.name || p.id}, ${name.toLowerCase()}`, { row: p, placeholder }));
  const key = `${state.opId} ${p.id}`;
  const found = about('phases', i);
  return h('tbody', { class: `${chosen(p) ? 'on' : ''} ${found.length ? 'advised' : ''}`, 'data-ptr': pointer('phases', i) },
    h('tr', {},
      h('td', { class: 'id' }, field(`phase-id-${i}`, p.id, typed => renumber(i, p, typed), { 'aria-label': `Id of ${titled(p)}`, spellcheck: 'false' })),
      h('td', { class: 'name' }, words(path('name'), p.name, `Phase ${p.id}, name`, { row: p, placeholder: 'Name' }),
        words(path('time'), p.time, `Phase ${p.name || p.id}, time`, { row: p, placeholder: 'Time, such as ~10 min', class: 'time' })),
      cell('summary', 'What happens', 'What the player sees and does'),
      cell('ends_when', 'Ends when', 'Not said yet'),
      cell('deadline', 'Deadline', 'None yet'),
      h('td', { class: 'act' }, movers(['phases'], i, rows, titled(p)),
        button('✕', () => removePhase(i, p), 'bare', { 'aria-label': `Remove ${titled(p)}`, title: 'Remove' }))),
    h('tr', { class: 'more' }, h('td', {}), h('td', { colspan: 5 }, advice(found),
      h('details', { open: unfolded.has(key), ontoggle: e => (e.target.open ? unfolded.add(key) : unfolded.delete(key)) },
        h('summary', { 'data-key': `details-${p.id}` }, p.details.length ? `${p.details.length} detail${p.details.length === 1 ? '' : 's'}` : 'Add details'),
        sentences(path('details'), p.details, `a detail of ${titled(p)}`, 'Add a detail, then Enter')))));
}

// The battle at a glance: a block for each phase, wider the longer its time says it is.
// The one picked here is also the one the map shows. Dragging a block along the row moves its phase in the order.
const weight = time => Math.min(20, Math.max(4, Number(time.match(/\d+/)?.[0] ?? 5)));
function movable(li, i, phases) {
  li.addEventListener('pointerdown', e => {
    if (e.button !== 0 || state.commenting) return;
    const places = [...li.parentElement.children].map(x => x.getBoundingClientRect());
    let to = null;
    const move = now => {
      const by = now.clientX - e.clientX;
      if (to === null && Math.abs(by) < 6) return;
      // Past the middle of another block is on its other side.
      const left = places[i].left + by;
      const middle = p => p.left + p.width / 2;
      to = by < 0 ? places.findIndex((p, k) => k === i || left < middle(p)) : places.findLastIndex((p, k) => k === i || left + places[i].width > middle(p));
      li.style.transform = `translateX(${by}px)`;
      li.classList.add('moving');
      [...li.parentElement.children].forEach((x, k) => { x.classList.toggle('before', k === to && to < i); x.classList.toggle('after', k === to && to > i); });
    };
    const end = now => {
      for (const [type, f] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) li.removeEventListener(type, f);
      if (to === null) return;
      li.addEventListener('click', stop => stop.stopImmediatePropagation(), { capture: true, once: true });
      if (now.type === 'pointerup' && to !== i) edit(`Move ${titled(phases[i])} to place ${to + 1}`, doc => moved(doc, ['phases'], i, to, phases));
      update();
    };
    li.setPointerCapture(e.pointerId);
    for (const [type, f] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) li.addEventListener(type, f);
  });
  return li;
}
const glance = phases => h('ol', { class: 'glance', 'aria-label': 'The phases in order' }, phases.map((p, i) => {
  const lacks = !p.ends_when.trim() ? 'No end yet' : !p.deadline.trim() ? 'No deadline' : null;
  return movable(h('li', { style: `flex-grow:${weight(p.time)}` }, button([h('b', {}, p.name || p.id), h('small', {}, p.time || 'No time yet'),
    h('small', { class: lacks ? 'caution' : 'ok' }, lacks ?? 'Ends')], () => update({ sel: { type: 'phase', id: p.id }, phase: p.id }), chosen(p) ? 'shown' : '',
  { 'data-key': `glance-${i}`, title: `Go to ${titled(p)}, or drag it to another place` })), i, phases);
}));

function phaseTable({ phases, start_phase: start }) {
  return [h('h3', {}, 'Phases'),
    !phases.length ? h('p', { class: 'dim' }, 'No phases yet. Each is a part of the battle with one thing going on: the deployment, the assault, the counter-attack. Add the first below.')
      : [glance(phases), h('table', { class: 'design phases' },
        h('thead', {}, h('tr', {}, ['', 'Phase', 'What happens', 'Ends when', 'Deadline', ''].map(t => h('th', {}, t)))), phases.map(phaseRows))],
    h('div', { class: 'under' }, adder('phase-add', 'Add a phase: type its name', name => edit(`Add phase ${name}`, doc => [{ op: 'add', path: '/phases/-',
      value: { id: nextId(doc.phases, '', doc.phases.length ? 1 : 0), name, time: '', summary: '', ends_when: '', deadline: '', details: [] } }])),
    phases.length > 0 && h('label', {}, h('span', { class: 'dim' }, 'The authoring page opens on'),
      choice('start-phase', start, [['', 'the first phase'], ...phases.map(p => [p.id, p.name || p.id])],
        v => edit(`The authoring page opens on ${v ? `phase ${v}` : 'the first phase'}`, doc => [put(doc, 'start_phase', v)])))),
    advice(about('start_phase'))];
}

// ---- objectives, endings, difficulty, economy: a ledger each

// Buttons for the phases an objective belongs to; none pressed means all of them.
function phaseToggles(path, row, what) {
  const { phases } = state.doc;
  const gone = row.phases.filter(id => !phases.some(p => p.id === id)).map(id => ({ id, name: 'There is no such phase' }));
  const all = [...phases, ...gone];
  const flip = id => () => set(path, all.map(p => p.id).filter(x => (x === id) !== row.phases.includes(x)), `${what}, its phases`, row);
  return h('div', { class: 'choose', role: 'group', 'aria-label': `The phases of ${what}` },
    all.map(p => button(p.id, flip(p.id), row.phases.includes(p.id) ? 'on' : '',
      { title: p.name, 'aria-pressed': String(row.phases.includes(p.id)), 'data-key': `${path.join('/')}/${p.id}` })),
    !row.phases.length && h('small', { class: 'dim' }, 'All'));
}

// columns: [name, class, (row, path) => what is in the cell], where path(key) leads to a member of the row.
function ledger(list, rows, columns, whatOf) {
  return h('table', { class: 'design' }, h('thead', {}, h('tr', {}, [...columns, ['', 'act']].map(([t, cls]) => h('th', { class: cls }, t)))),
    rows.map((row, i) => {
      const found = about(...list, i);
      return h('tbody', { class: found.length > 0 && 'advised', 'data-ptr': pointer(...list, i) },
        h('tr', {}, columns.map(([name, cls, cell]) => h('td', { class: cls, 'data-label': name }, cell(row, key => [...list, i, key]))),
          h('td', { class: 'act' }, movers(list, i, rows, whatOf(row)), remove([...list, i], row, whatOf(row)))),
        found.length > 0 && h('tr', { class: 'more' }, h('td', { colspan: columns.length + 1 }, advice(found))));
    }));
}

function objectives({ objectives: rows, phases }) {
  const cell = (key, says, placeholder) => (o, path) => words(path(key), o[key], `Objective ${o.id}, ${says}`, { row: o, placeholder });
  const refuse = o => id => {
    if (id === o.id || (id && !rows.some(x => x.id === id))) return false;
    toast(id ? `There is an objective ${id} already.` : 'An objective needs an id.');
    return true;
  };
  return [h('h3', {}, 'Objectives'),
    rows.length ? ledger(['objectives'], rows, [
      ['ID', 'id', (o, path) => words(path('id'), o.id, `Objective ${o.id}, id`, { row: o, refuse: refuse(o), spellcheck: 'false' })],
      ['Text', 'wide', cell('text', 'text', 'Take the village')],
      ['Counter', 'wide', cell('counter', 'counter', 'None')],
      ['Fails when', '', cell('fails_when', 'when it fails', 'Never')],
      ['Phases', 'in', (o, path) => (phases.length ? phaseToggles(path('phases'), o, `Objective ${o.id}`) : h('span', { class: 'dim' }, 'All'))],
    ], o => `objective ${o.id}`) : h('p', { class: 'dim' }, 'No objectives yet. Each is a line in the player’s list, with a counter that shows how far it is.'),
    adder('objective-add', 'Add an objective: type its text', text =>
      add(['objectives'], { id: nextId(rows, 'P'), text, counter: '', fails_when: '', phases: [] }, `Add objective: ${text}`))];
}

const KINDS = [['win', 'Win'], ['loss', 'Loss']];
function endings({ endings: rows }) {
  const name = e => e.grade || e.id;
  const cell = (key, placeholder) => (e, path) => words(path(key), e[key], `Ending ${name(e)}, ${key}`, { row: e, placeholder });
  return [h('h3', {}, 'Endings'), advice(findings().filter(f => f.where === '/endings')),
    rows.length ? ledger(['endings'], rows, [
      ['Result', 'kind', (e, path) => choice(path('kind').join('/'), e.kind, KINDS, v => set(path('kind'), v, `Ending ${name(e)} is a ${v}`, e),
        { class: e.kind === 'win' ? 'ok' : 'bad', 'aria-label': `Result of ending ${name(e)}` })],
      ['Grade', '', cell('grade', 'Such as Total victory')],
      ['When', 'wide', cell('when', 'Not said yet')],
      ['Text', '', cell('text', 'What the player reads')],
    ], e => `ending ${name(e)}`) : h('p', { class: 'dim' }, 'No endings yet. The battle needs a way to win and a way to lose.'),
    h('div', { class: 'btns' }, KINDS.map(([kind, text]) => button(`Add a ${text.toLowerCase()}`, () =>
      add(['endings'], { id: nextId(rows, 'end'), kind, grade: '', text: '', when: '' }, `Add a ${text.toLowerCase()}`), '', { 'data-key': `ending-add-${kind}` })))];
}

const difficulty = ({ difficulty: rows }) => h('section', {}, h('h3', {}, 'Difficulty'),
  rows.length ? ledger(['difficulty'], rows, [
    ['Level', '', (d, path) => words(path('name'), d.name, `Difficulty ${d.name}, name`, { row: d, refuse: v => !v })],
    ['What changes', 'wide', (d, path) => words(path('text'), d.text, `Difficulty ${d.name}`, { row: d, placeholder: 'Fewer tanks in each wave' })],
  ], d => `difficulty ${d.name}`) : h('p', { class: 'dim' }, 'No levels yet: it plays the same for everyone.'),
  adder('difficulty-add', 'Add a level, such as Hard', name => add(['difficulty'], { name, text: '' }, `Add difficulty ${name}`)));

const economy = ({ economy: { text, numbers } }) => h('section', {}, h('h3', {}, 'Economy'),
  words(['economy', 'text'], text, 'Economy', { placeholder: 'What the player buys with, and when more comes' }),
  numbers.length > 0 && ledger(['economy', 'numbers'], numbers, [
    ['Number', 'wide', (n, path) => words(path('name'), n.name, `Number ${n.name}, name`, { row: n, refuse: v => !v })],
    ['Value', '', (n, path) => field(path('value').join('/'), String(n.value), v => { set(path('value'), Number(v), `${n.name}: ${v}`, n); return true; },
      { type: 'number', step: 'any', required: true, 'aria-label': `Value of ${n.name}` })],
  ], n => `the number ${n.name}`),
  adder('economy-add', 'Add a number, such as Points to deploy', name => add(['economy', 'numbers'], { name, value: 0 }, `Add the number ${name}`)));

let last = null;   // the selection already scrolled to
export function drawPhases(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  // What no row here can show: the marks are edited on the map, and the authoring page is the whole.
  const others = findings().filter(f => !/^\/(phases|start_phase|objectives|endings)(\/|$)/.test(f.where ?? ''));
  refresh(el, h('h2', {}, 'Phases and objectives'), advice(others), phaseTable(doc), objectives(doc), endings(doc),
    h('div', { class: 'quarters' }, difficulty(doc), economy(doc)));
  if (state.sel !== last) el.querySelector('tbody.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
