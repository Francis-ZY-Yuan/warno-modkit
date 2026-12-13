// Phases and objectives: the battle as a table, phase by phase, then what the player is asked to do, how it ends, how
// hard it is and what it pays. What the design's checks say is shown on the row it is about.
import { h, button, choice, field, refresh, toast } from './dom.js';
import { state, edit, update } from './store.js';
import { pointer, put } from './patch.js';
import { add, adder, at, moved, movers, nextId, remove, sentences, set, words } from './editors.js';
import { hasDesign, oldStudio, stepOf } from './route.js';
import { t, told } from './i18n.js';

// ---- advice: the findings about a place in the document, or anything in it

const findings = () => stepOf('phases')?.problems ?? [];
// A field written since the server last answered no longer lacks what the finding says.
const settledSince = f => /\/(ends_when|deadline)$/.test(f.where ?? '') && Boolean(at(state.doc, f.where.slice(1).split('/')));
const about = (...path) => findings().filter(f => !settledSince(f) && `${f.where}/`.startsWith(`${pointer(...path)}/`));
const advice = found => found.length > 0 && h('ul', { class: 'advice' }, found.map(f => h('li', {}, told(f.message))));

// ---- the phases

const titled = p => t('what.phase', { name: p.name || p.id });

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
  if (only && !confirm(t('phase.remove.ask', { what: titled(p), n: only }))) return;
  edit(t('remove.what', { what: titled(p) }), doc => {
    if (doc.phases[i]?.id !== p.id) return null;
    return [{ op: 'remove', path: pointer('phases', i) }, ...(alone(doc, i, p.id) ? [
      ...inTheOthers(doc, p.id, phases => phases.filter(x => x !== p.id)),
      ...(doc.start_phase === p.id ? [put(doc, 'start_phase', '')] : [])] : [])];
  });
}

function renumber(i, p, typed) {
  const id = typed.trim();
  if (!id) return false;
  if (!alone(state.doc, i, id)) { toast(t('phase.taken', { id })); return false; }
  edit(t('edit.phase.id', { name: p.name || p.id, id }), doc => {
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
  const partOf = part => t('what.part', { name: t('phase.named', { name: p.name || p.id }), part });
  const cell = (key, name, placeholder) => h('td', { 'data-label': name, class: key },
    words(path(key), p[key], partOf(name), { row: p, placeholder }));
  const key = `${state.opId} ${p.id}`;
  const found = about('phases', i);
  return h('tbody', { class: `${chosen(p) ? 'on' : ''} ${found.length ? 'advised' : ''}`, 'data-ptr': pointer('phases', i) },
    h('tr', {},
      h('td', { class: 'id' }, field(`phase-id-${i}`, p.id, typed => renumber(i, p, typed), { 'aria-label': t('phase.id', { what: titled(p) }), spellcheck: 'false' })),
      h('td', { class: 'name' }, words(path('name'), p.name, partOf(t('part.name')), { row: p, placeholder: t('name') }),
        words(path('time'), p.time, partOf(t('part.time')), { row: p, placeholder: t('phase.time.add'), class: 'time' })),
      cell('summary', t('phase.summary'), t('phase.summary.add')),
      cell('ends_when', t('phase.ends'), t('phase.unsaid')),
      cell('deadline', t('phase.deadline'), t('phase.deadline.none')),
      h('td', { class: 'act' }, movers(['phases'], i, rows, titled(p)),
        button('✕', () => removePhase(i, p), 'bare', { 'aria-label': t('remove.what', { what: titled(p) }), title: t('remove') }))),
    h('tr', { class: 'more' }, h('td', {}), h('td', { colspan: 5 }, advice(found),
      h('details', { open: unfolded.has(key), ontoggle: e => (e.target.open ? unfolded.add(key) : unfolded.delete(key)) },
        h('summary', { 'data-key': `details-${p.id}` }, p.details.length ? t('phase.details', { n: p.details.length }) : t('phase.details.add')),
        sentences(path('details'), p.details, t('phase.detail', { what: titled(p) }), t('phase.detail.add'))))));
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
      if (now.type === 'pointerup' && to !== i) edit(t('edit.phase.move', { what: titled(phases[i]), place: to + 1 }), doc => moved(doc, ['phases'], i, to, phases));
      update();
    };
    li.setPointerCapture(e.pointerId);
    for (const [type, f] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) li.addEventListener(type, f);
  });
  return li;
}
const glance = phases => h('ol', { class: 'glance', 'aria-label': t('phase.order') }, phases.map((p, i) => {
  const lacks = !p.ends_when.trim() ? t('phase.noEnd') : !p.deadline.trim() ? t('phase.noDeadline') : null;
  return movable(h('li', { style: `flex-grow:${weight(p.time)}` }, button([h('b', {}, p.name || p.id), h('small', {}, p.time || t('phase.noTime')),
    h('small', { class: lacks ? 'caution' : 'ok' }, lacks ?? t('phase.hasEnd'))], () => update({ sel: { type: 'phase', id: p.id }, phase: p.id }), chosen(p) ? 'shown' : '',
  { 'data-key': `glance-${i}`, title: t('phase.go', { what: titled(p) }) })), i, phases);
}));

function phaseTable({ phases, start_phase: start }) {
  return [h('h3', {}, t('phases')),
    !phases.length ? h('p', { class: 'dim' }, t('phases.none'))
      : [glance(phases), h('table', { class: 'design phases' },
        h('thead', {}, h('tr', {}, ['', t('phase'), t('phase.summary'), t('phase.ends'), t('phase.deadline'), ''].map(t => h('th', {}, t)))), phases.map(phaseRows))],
    h('div', { class: 'under' }, adder('phase-add', t('phase.add'), name => edit(t('edit.phase.add', { name }), doc => [{ op: 'add', path: '/phases/-',
      value: { id: nextId(doc.phases, '', doc.phases.length ? 1 : 0), name, time: '', summary: '', ends_when: '', deadline: '', details: [] } }])),
    phases.length > 0 && h('label', {}, h('span', { class: 'dim' }, t('phase.opens')),
      choice('start-phase', start, [['', t('phase.first')], ...phases.map(p => [p.id, p.name || p.id])],
        v => edit(t('edit.value', { what: t('phase.opens'), value: v ? t('what.phase', { name: v }) : t('phase.first') }), doc => [put(doc, 'start_phase', v)])))),
    advice(about('start_phase'))];
}

// ---- objectives, endings, difficulty, economy: a ledger each

// Buttons for the phases an objective belongs to; none pressed means all of them.
function phaseToggles(path, row, what) {
  const { phases } = state.doc;
  const gone = row.phases.filter(id => !phases.some(p => p.id === id)).map(id => ({ id, name: t('phase.unknown') }));
  const all = [...phases, ...gone];
  const flip = id => () => set(path, all.map(p => p.id).filter(x => (x === id) !== row.phases.includes(x)), t('what.part', { name: what, part: t('phases') }), row);
  return h('div', { class: 'choose', role: 'group', 'aria-label': t('phases.of', { what }) },
    all.map(p => button(p.id, flip(p.id), row.phases.includes(p.id) ? 'on' : '',
      { title: p.name, 'aria-pressed': String(row.phases.includes(p.id)), 'data-key': `${path.join('/')}/${p.id}` })),
    !row.phases.length && h('small', { class: 'dim' }, t('all')));
}

// columns: [name, class, (row, path) => what is in the cell], where path(key) leads to a member of the row.
function ledger(list, rows, columns, whatOf) {
  return h('table', { class: 'design' }, h('thead', {}, h('tr', {}, columns.map(([name, cls]) => h('th', { class: cls }, name)), h('th', { class: 'act' }))),
    rows.map((row, i) => {
      const found = about(...list, i);
      return h('tbody', { class: found.length > 0 && 'advised', 'data-ptr': pointer(...list, i) },
        h('tr', {}, columns.map(([name, cls, cell]) => h('td', { class: cls, 'data-label': name }, cell(row, key => [...list, i, key]))),
          h('td', { class: 'act' }, movers(list, i, rows, whatOf(row)), remove([...list, i], row, whatOf(row)))),
        found.length > 0 && h('tr', { class: 'more' }, h('td', { colspan: columns.length + 1 }, advice(found))));
    }));
}

function objectives({ objectives: rows, phases }) {
  const cell = (key, says, placeholder) => (o, path) => words(path(key), o[key], t('what.part', { name: t('objective.named', { id: o.id }), part: says }), { row: o, placeholder });
  const refuse = o => id => {
    if (id === o.id || (id && !rows.some(x => x.id === id))) return false;
    toast(id ? t('objective.taken', { id }) : t('objective.needsId'));
    return true;
  };
  return [h('h3', {}, t('objectives')),
    rows.length ? ledger(['objectives'], rows, [
      [t('id'), 'id', (o, path) => words(path('id'), o.id, t('what.part', { name: t('objective.named', { id: o.id }), part: t('id') }), { row: o, refuse: refuse(o), spellcheck: 'false' })],
      [t('text'), 'wide', cell('text', t('text'), t('objective.example'))],
      [t('objective.counter'), 'wide', cell('counter', t('objective.counter'), t('none.short'))],
      [t('objective.fails'), '', cell('fails_when', t('objective.fails'), t('never'))],
      [t('phases'), 'in', (o, path) => (phases.length ? phaseToggles(path('phases'), o, t('objective.named', { id: o.id })) : h('span', { class: 'dim' }, t('all')))],
    ], o => t('what.objective', { id: o.id })) : h('p', { class: 'dim' }, t('objectives.none')),
    adder('objective-add', t('objective.add'), text =>
      add(['objectives'], { id: nextId(rows, 'P'), text, counter: '', fails_when: '', phases: [] }, t('edit.objective.add', { text })))];
}

const KINDS = () => [['win', t('ending.win')], ['loss', t('ending.loss')]];
function endings({ endings: rows }) {
  const name = e => e.grade || e.id;
  const cell = (key, placeholder) => (e, path) => words(path(key), e[key], t('what.part', { name: t('ending.named', { name: name(e) }), part: t(`ending.${key}`) }), { row: e, placeholder });
  return [h('h3', {}, t('endings')), advice(findings().filter(f => f.where === '/endings')),
    rows.length ? ledger(['endings'], rows, [
      [t('ending.result'), 'kind', (e, path) => choice(path('kind').join('/'), e.kind, KINDS(), v => set(path('kind'), v, t('edit.value', { what: t('ending.named', { name: name(e) }), value: t(`ending.${v}`) }), e),
        { class: e.kind === 'win' ? 'ok' : 'bad', 'aria-label': t('ending.result.of', { name: name(e) }) })],
      [t('ending.grade'), '', cell('grade', t('ending.grade.example'))],
      [t('ending.when'), 'wide', cell('when', t('phase.unsaid'))],
      [t('ending.text'), '', cell('text', t('ending.text.help'))],
    ], e => t('what.ending', { name: name(e) })) : h('p', { class: 'dim' }, t('endings.none')),
    h('div', { class: 'btns' }, KINDS().map(([kind]) => button(t(`ending.add.${kind}`), () =>
      add(['endings'], { id: nextId(rows, 'end'), kind, grade: '', text: '', when: '' }, t(`ending.add.${kind}`)), '', { 'data-key': `ending-add-${kind}` })))];
}

const difficulty = ({ difficulty: rows }) => h('section', {}, h('h3', {}, t('difficulty')),
  rows.length ? ledger(['difficulty'], rows, [
    [t('difficulty.level'), '', (d, path) => words(path('name'), d.name, t('what.part', { name: t('difficulty.named', { name: d.name }), part: t('part.name') }), { row: d, refuse: v => !v })],
    [t('difficulty.changes'), 'wide', (d, path) => words(path('text'), d.text, t('difficulty.named', { name: d.name }), { row: d, placeholder: t('difficulty.example') })],
  ], d => t('what.difficulty', { name: d.name })) : h('p', { class: 'dim' }, t('difficulty.none')),
  adder('difficulty-add', t('difficulty.add'), name => add(['difficulty'], { name, text: '' }, t('edit.difficulty.add', { name }))));

const economy = ({ economy: { text, numbers } }) => h('section', {}, h('h3', {}, t('economy')),
  words(['economy', 'text'], text, t('economy'), { placeholder: t('economy.help') }),
  numbers.length > 0 && ledger(['economy', 'numbers'], numbers, [
    [t('number'), 'wide', (n, path) => words(path('name'), n.name, t('what.part', { name: t('what.number', { name: n.name }), part: t('part.name') }), { row: n, refuse: v => !v })],
    [t('value'), '', (n, path) => field(path('value').join('/'), String(n.value), v => { set(path('value'), Number(v), t('edit.value', { what: n.name, value: v }), n); return true; },
      { type: 'number', step: 'any', required: true, 'aria-label': t('value.of', { name: n.name }) })],
  ], n => t('what.number', { name: n.name })),
  adder('economy-add', t('economy.add'), name => add(['economy', 'numbers'], { name, value: 0 }, t('edit.economy.add', { name }))));

let last = null;   // the selection already scrolled to
export function drawPhases(el) {
  const { doc } = state;
  if (!hasDesign(doc)) { refresh(el, oldStudio()); return; }
  // What no row here can show: the marks are edited on the map, and the authoring page is the whole.
  const others = findings().filter(f => !/^\/(phases|start_phase|objectives|endings)(\/|$)/.test(f.where ?? ''));
  refresh(el, h('h2', {}, t('step.phases')), advice(others), phaseTable(doc), objectives(doc), endings(doc),
    h('div', { class: 'quarters' }, difficulty(doc), economy(doc)));
  if (state.sel !== last) el.querySelector('tbody.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
