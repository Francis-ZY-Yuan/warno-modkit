// What is drawn over the map picture. Document positions are minimap px; shapes are drawn in screen px, so lines and
// handles keep their size at every zoom. Elements the mouse can take hold of carry data-hit, data-id and data-corner.
import { s } from './dom.js';
import { state } from './store.js';
import { pointer } from './patch.js';
import { refersTo, same, SIDES } from './doc.js';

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

// `draft` is a point or corner being dragged: it stands in for the document's own position.
export function overlay({ toScreen, draft, playable }) {
  const { doc, layers, sel, preview } = state;
  const beat = sel?.type === 'beat' ? doc.flow.beats.find(b => b.id === sel.id) : sel?.type === 'flow' ? doc.flow : null;
  const path = ring => ring.map(p => toScreen(p).join()).join(' ');
  const drafted = (type, id) => draft?.type === type && draft.id === id;
  const chosen = (type, id) => sel?.type === type && sel.id === id;
  const pointAt = p => (drafted('point', p.id) ? draft.at : p.at);
  const ringOf = z => (drafted('zone', z.id) ? z.ring.toSpliced(draft.corner, draft.insert ? 0 : 1, draft.at) : z.ring);

  function zone(z) {
    const ring = ringOf(z);
    const [x, y] = toScreen(middle(ring));
    const marks = `${chosen('zone', z.id) ? ' sel' : ''}${refersTo(beat, z.id) ? ' ref' : ''}`;
    return s('g', { 'data-ptr': pointer('zones', doc.zones.indexOf(z)) },
      s('polygon', { points: path(ring), class: `zone ${z.side} ${z.kind}${marks}`, 'data-hit': 'zone', 'data-id': z.id }),
      s('text', { x, y, 'text-anchor': 'middle' }, z.id));
  }

  function handles() {
    const z = doc.zones.find(it => chosen('zone', it.id));
    if (!z) return [];
    const ring = ringOf(z);
    const mids = draft ? [] : ring.map((p, i) => {
      const [cx, cy] = toScreen(middle([p, ring[(i + 1) % ring.length]]));
      return s('circle', { cx, cy, r: 5, class: 'mid', 'data-hit': 'mid', 'data-id': z.id, 'data-corner': i + 1 }, s('title', {}, 'Add a corner'));
    });
    return [...mids, ...ring.map((p, i) => {
      const [x, y] = toScreen(p);
      return s('rect', { x: x - 5, y: y - 5, width: 10, height: 10, class: sel.corner === i ? 'corner sel' : 'corner', 'data-hit': 'corner', 'data-id': z.id, 'data-corner': i });
    })];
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

  // Where units bought after the launch come in. None of its own means the map's entries, which are not in the document.
  function arrival(a, cls) {
    const [x, y] = toScreen(middle([a.start, a.end]));
    return s('g', {}, arrows([a.start, a.end], `${cls} ${a.kind}`),
      s('text', { x: x + 8, y: y - 8 }, `${a.id} (${cls === 'proposed' ? 'proposed, ' : ''}${a.kind})`));
  }

  // Where a wave drives: from its spawn along its route, which left empty is the point the mission holds.
  function route(of, b, cls) {
    const { spawn, route: legs } = b?.params ?? {};
    const stops = [spawn, ...(legs?.length ? legs : [of.flow.params.hold_at])].map(id => of.points.find(p => p.id === id));
    if (b?.kind !== 'wave' || stops.length < 2 || stops.includes(undefined)) return null;
    return arrows(stops.map(p => (of === doc ? pointAt(p) : p.at)), cls);
  }

  function cut([x0, y0, x1, y1]) {
    const [x, y] = toScreen([x0, y0]);
    const [right, bottom] = toScreen([x1, y1]);
    return s('g', {}, s('rect', { x, y, width: right - x, height: bottom - y, class: 'cut' }),
      s('text', { x: x + 6, y: y + 16 }, 'Map cut'));
  }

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

  return s('g', {},
    layers['Playable area'] && playable?.length > 0 && s('polygon', { points: path(playable), class: 'playable' }),
    layers['Playable area'] && doc.map.cut && cut(doc.map.cut),
    layers.Zones && doc.zones.map(zone),
    sel?.type === 'beat' && route(doc, beat, beat?.params.side === 'ally' ? 'player' : 'enemy'),
    layers.Arrivals && doc.arrivals?.map(a => arrival(a, 'arrival')),
    layers.Units && doc.points.map(units),
    layers.Zones && handles(),
    layers.Points && doc.points.map(point),
    preview && ghosts(preview.doc));
}
