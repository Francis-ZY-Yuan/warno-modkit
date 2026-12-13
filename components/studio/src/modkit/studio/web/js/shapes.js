// What is drawn over the map picture. Document positions are minimap px; shapes are drawn in screen px, so lines and
// handles keep their size at every zoom. Elements the pointer can take hold of carry data-hit, and data-id, data-corner
// and data-grip where they have one.
import { s } from './dom.js';
import { state } from './store.js';
import { pointer } from './patch.js';
import { refersTo, same, SIDES } from './doc.js';
import { boxOf, gripAt, GRIPS, isBox, sized } from './boxes.js';

export const middle = ring => [0, 1].map(i => ring.reduce((sum, p) => sum + p[i], 0) / ring.length);

// The sheet's margin: a frame with the document's own coordinates along the top and the left side. They stay in view
// when the sheet is larger than the window.
export const MARGIN = { x: 34, y: 22 };
export function sheetFrame([w, t], toScreen, k, box) {
  const [x0, y0] = toScreen([0, 0]);
  const [x1, y1] = toScreen([w, t]);
  const step = [8, 16, 32, 64, 128, 256, 512].find(n => n * k >= 56) ?? 1024;
  const top = Math.max(y0, MARGIN.y);
  const left = Math.max(x0, MARGIN.x);
  const lines = [];
  for (let v = 0; v <= w; v += step) {
    const x = x0 + v * k;
    if (x < left - 1 || x > box.width) continue;
    lines.push(s('line', { x1: x, x2: x, y1: Math.max(y0, 0), y2: Math.min(y1, box.height), class: 'grid' }),
      s('line', { x1: x, x2: x, y1: top - 5, y2: top, class: 'tickmark' }),
      s('text', { x, y: top - 8, 'text-anchor': 'middle', class: 'gridnum' }, String(v)));
  }
  for (let v = 0; v <= t; v += step) {
    const y = y0 + v * k;
    if (y < top - 1 || y > box.height) continue;
    lines.push(s('line', { x1: Math.max(x0, 0), x2: Math.min(x1, box.width), y1: y, y2: y, class: 'grid' }),
      s('line', { x1: left - 5, x2: left, y1: y, y2: y, class: 'tickmark' }),
      s('text', { x: left - 8, y: y + 4, 'text-anchor': 'end', class: 'gridnum' }, String(v)));
  }
  return s('g', {}, s('rect', { x: x0, y: y0, width: x1 - x0, height: y1 - y0, class: 'frame' }), lines);
}

// A handle: what is seen, over a larger square to take hold of, large enough for a finger.
export const handle = ([x, y], shape, hit, title) => s('g', { class: `handle ${hit['data-grip'] ?? ''}`, ...hit },
  s('rect', { x: x - 13, y: y - 13, width: 26, height: 26, class: 'reach', ...hit }), shape, title && s('title', {}, title));
export const square = ([x, y], cls, r = 5) => s('rect', { x: x - r, y: y - r, width: 2 * r, height: 2 * r, class: cls });

// `draft` is what is being dragged (map.js): it stands in for the document's own position. `area` is the box that is
// played on: the document's cut, or the whole map's. `plan` is what markshapes.js made of the marks, and `stock` the
// map's own zones that the document names.
export function overlay({ toScreen, draft, playable, area, size: sheetSize, plan, stock }) {
  const { doc, layers, sel, preview } = state;
  const beat = sel?.type === 'beat' ? doc.flow.beats.find(b => b.id === sel.id) : sel?.type === 'flow' ? doc.flow : null;
  const path = ring => ring.map(p => toScreen(p).join()).join(' ');
  const drafted = (type, id) => draft?.type === type && draft.id === id;
  const chosen = (type, id) => sel?.type === type && sel.id === id;
  const pointAt = p => (drafted('point', p.id) ? draft.at : p.at);
  const ringOf = z => (drafted('zone', z.id) ? draft.ring : z.ring);

  const rect = ([x0, y0, x1, y1]) => {
    const [[x, y], [right, bottom]] = [toScreen([x0, y0]), toScreen([x1, y1])];
    return { x, y, width: right - x, height: bottom - y };
  };
  // A side too short on the screen has no handle between its corners.
  const gripsOf = box => {
    const { width, height } = rect(box);
    return GRIPS.filter(grip => grip.length === 2 || ('ns'.includes(grip) ? width : height) >= 60);
  };

  function zone(z) {
    const ring = ringOf(z);
    const [x, y] = toScreen(middle(ring));
    const marks = `${chosen('zone', z.id) ? ' sel' : ''}${refersTo(beat, z.id) ? ' ref' : ''}`;
    return s('g', { 'data-ptr': pointer('zones', doc.zones.indexOf(z)) },
      s('polygon', { points: path(ring), class: `zone ${z.side} ${z.kind}${marks}`, 'data-hit': 'zone', 'data-id': z.id }),
      s('text', { x, y, 'text-anchor': 'middle' }, z.label || z.id));
  }

  function stockZone({ name, points, ring }) {
    const [[x], [, y]] = [toScreen(middle(ring)), toScreen([0, Math.min(...ring.map(p => p[1]))])];
    return s('g', {}, s('polygon', { points: path(ring), class: 'stockzone' }), s('text', { x, y: y + 18, 'text-anchor': 'middle', class: 'stockname' }, `${name} · ${points}`));
  }

  function handles() {
    const z = doc.zones.find(it => chosen('zone', it.id));
    if (!z) return [];
    const ring = ringOf(z);
    const hit = (name, rest) => ({ 'data-hit': name, 'data-id': z.id, ...rest });
    if (isBox(ring)) {   // its corners and sides resize it; with another corner it becomes a free shape
      const box = boxOf(ring);
      return gripsOf(box).map(grip => {
        const at = gripAt(box, grip);
        const corner = ring.findIndex(p => same(p, at));
        return handle(toScreen(at), square(toScreen(at), corner >= 0 && sel.corner === corner ? 'corner sel' : 'corner'),
          hit('zone', { 'data-grip': grip, ...(corner >= 0 && { 'data-corner': corner }) }));
      });
    }
    const mids = draft ? [] : ring.map((p, i) => {
      const [cx, cy] = toScreen(middle([p, ring[(i + 1) % ring.length]]));
      return handle([cx, cy], s('circle', { cx, cy, r: 5, class: 'mid' }), hit('mid', { 'data-corner': i + 1 }), 'Add a corner');
    });
    return [...mids, ...ring.map((p, i) =>
      handle(toScreen(p), square(toScreen(p), sel.corner === i ? 'corner sel' : 'corner'), hit('corner', { 'data-corner': i })))];
  }

  function point(p) {
    const [x, y] = toScreen(pointAt(p));
    const marks = `${chosen('point', p.id) ? ' sel' : ''}${refersTo(beat, p.id) ? ' ref' : ''}`;
    return s('g', { 'data-ptr': pointer('points', doc.points.indexOf(p)) }, s('circle', { cx: x, cy: y, r: 7, class: `point${marks}`, 'data-hit': 'point', 'data-id': p.id }),
      s('text', { x: x + 12, y: y + 4 }, p.label || p.id));
  }

  // How many units of each side spawn at a point: player to the left, enemy to the right.
  const units = p => SIDES.map((side, lane) => {
    const count = doc.forces[side].reduce((n, r) => n + (r.spawn === p.id ? r.count : 0), 0);
    if (!count) return null;
    const [x, y] = toScreen(pointAt(p));
    const left = x - 38 + lane * 40;
    return s('g', {}, s('rect', { x: left, y: y - 28, width: 36, height: 17, class: `unit ${side}` }),
      s('text', { x: left + 18, y: y - 15, 'text-anchor': 'middle' }, `×${count}`));
  });

  // A line through map positions with an arrow head at each stop.
  function arrows(stops, cls) {
    const at = stops.map(toScreen);
    const heads = at.slice(1).map(([x, y], i) => {
      const turn = Math.atan2(y - at[i][1], x - at[i][0]) * 180 / Math.PI;
      return s('path', { d: 'M-12 -6L0 0L-12 6Z', transform: `translate(${x} ${y}) rotate(${turn}) translate(-9 0)`, class: `head ${cls}` });
    });
    return s('g', {}, s('polyline', { points: path(stops), class: `route ${cls}` }), heads);
  }

  const arrivalNow = a => (drafted('arrival', a.id) ? draft.arrival : a);

  // Where units bought after the launch come in. None of its own means the map's entries, which are not in the document.
  function arrival(a, cls) {
    const [x, y] = toScreen(middle([a.start, a.end]));
    return s('g', { 'data-ptr': cls === 'arrival' && pointer('arrivals', doc.arrivals.findIndex(x => x.id === a.id)) }, arrows([a.start, a.end], `${cls} ${a.kind}`),
      s('text', { x: x + 8, y: y - 8 }, `${a.id} (${cls === 'proposed' ? 'proposed, ' : ''}${a.kind})`));
  }

  const arrivalHandles = a => ['start', 'end'].map(part => {
    const at = toScreen(arrivalNow(a)[part]);
    return handle(at, square(at, `corner${chosen('arrival', a.id) ? ' sel' : ''}`), { 'data-hit': 'arrival', 'data-id': a.id, 'data-part': part }, `The ${part} of arrival ${a.id}`);
  });

  // Where a wave drives: from its spawn along its route, which left empty is the point the mission holds.
  function route(of, b, cls) {
    const { spawn, route: legs } = b?.params ?? {};
    const stops = [spawn, ...(legs?.length ? legs : [of.flow.params.hold_at])].map(id => of.points.find(p => p.id === id));
    if (b?.kind !== 'wave' || stops.length < 2 || stops.includes(undefined)) return null;
    return arrows(stops.map(p => (of === doc ? pointAt(p) : p.at)), cls);
  }

  const pulled = draft?.type === 'cut' ? draft : null;   // the box as it is dragged, and where it would come to lie
  const played = pulled ? pulled.snap ?? pulled.box : area;

  function cut() {
    const r = rect(played);
    const cutNow = pulled || doc.map.cut;
    const sheet = rect([0, 0, ...sheetSize]);
    const frame = ({ x, y, width, height }) => `M${x} ${y}h${width}v${height}h${-width}Z`;
    return s('g', { 'data-ptr': pointer('map', 'cut') },
      cutNow && s('path', { d: frame(sheet) + frame(r), 'fill-rule': 'evenodd', class: 'unplayed' }),
      s('rect', { ...r, class: `cut${sel?.type === 'cut' ? ' sel' : ''}${cutNow ? '' : ' whole'}` }),
      pulled && s('rect', { ...rect(pulled.box), class: 'pulled' }),
      s('rect', { ...r, class: 'edge', 'data-hit': 'cut' }),
      s('text', cutNow && r.y > MARGIN.y + 24 ? { x: r.x, y: r.y - 12 } : { x: r.x + 12, y: r.y + 20 }, cutNow ? `Playable area, ${sized(played)}` : 'Playable area: the whole map'));
  }

  const cutHandles = () => gripsOf(pulled ? pulled.box : area).map(grip => {
    const at = toScreen(gripAt(pulled ? pulled.box : area, grip));
    return handle(at, square(at, 'cutgrip', sel?.type === 'cut' ? 6 : 4), { 'data-hit': 'cut', 'data-grip': grip }, 'Resize the playable area');
  });

  // What a proposal adds, moves or removes, over what is there now.
  function ghosts(next) {
    const out = next.flow.beats.filter(b => !doc.flow.beats.some(now => same(now, b))).map(b => route(next, b, 'proposed'));
    out.push(...(next.arrivals ?? []).filter(a => !doc.arrivals?.some(now => same(now, a))).map(a => arrival(a, 'proposed')));
    for (const p of next.points) {
      const now = doc.points.find(it => it.id === p.id);
      if (now && same(now.at, p.at)) continue;
      const [x, y] = toScreen(p.at);
      if (now) {
        const [x1, y1] = toScreen(now.at);
        out.push(s('line', { x1, y1, x2: x, y2: y, class: 'ghostline' }));
      }
      out.push(s('circle', { cx: x, cy: y, r: 10, class: 'ghost' }), s('text', { x: x + 15, y: y + 4 }, `${p.label || p.id} (proposed)`));
    }
    for (const z of next.zones) {
      const now = doc.zones.find(it => it.id === z.id);
      if (now && same([now.ring, now.side, now.kind], [z.ring, z.side, z.kind])) continue;
      const [x, y] = toScreen(middle(z.ring));
      out.push(s('polygon', { points: path(z.ring), class: 'ghost' }), s('text', { x, y: y + 16, 'text-anchor': 'middle' }, `${z.id} (proposed)`));
    }
    for (const p of doc.points.filter(it => !next.points.some(n => n.id === it.id))) {
      const [x, y] = toScreen(p.at);
      out.push(s('path', { d: `M${x - 9} ${y - 9}l18 18m0 -18l-18 18`, class: 'ghost gone' }));
    }
    for (const z of doc.zones.filter(it => !next.zones.some(n => n.id === it.id))) {
      out.push(s('polygon', { points: path(z.ring), class: 'ghost gone' }));
    }
    return out;
  }

  return s('g', { style: plan.colours },
    layers['Playable area'] && playable?.length > 0 && s('polygon', { points: path(playable), class: 'playable' }),
    layers['Playable area'] && cut(),
    layers.Zones && stock.map(stockZone),
    layers.Zones && doc.zones.map(zone),
    sel?.type === 'beat' && route(doc, beat, beat?.params.side === 'ally' ? 'player' : 'enemy'),
    layers.Arrivals && doc.arrivals?.map(a => arrival(arrivalNow(a), 'arrival')),
    layers.Marks && plan.marks,
    layers.Units && doc.points.map(units),
    layers['Playable area'] && cutHandles(),
    layers.Zones && handles(),
    layers.Arrivals && doc.arrivals?.map(arrivalHandles),
    layers.Points && doc.points.map(point),
    layers.Marks && plan.handles,
    preview && ghosts(preview.doc), plan.ghosts);
}
