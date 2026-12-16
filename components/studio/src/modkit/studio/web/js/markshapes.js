// The plan drawn over the map, as the authoring page draws it (modkit.ops.storyboard): the same shapes and proportions,
// kept readable at every zoom. Elements the pointer can take hold of carry data-hit="mark", data-id and data-part.
import { s } from './dom.js';
import { state } from './store.js';
import { pointer } from './patch.js';
import { same } from './doc.js';
import { handle, square } from './shapes.js';
import { nameOf, symbolUrl, unitOf } from './units.js';
import { colourOf, half, markOf, marksOf, phaseNow, showsIn, sideColours, sideOfStyle, stops, tint } from './marks.js';
import { t } from './i18n.js';

// `k`: screen px to a map px. `area`: the box that is played on, by which the authoring page sizes its shapes.
export function planLayer({ toScreen, k, area, draft }) {
  const { doc, sel, preview } = state;
  const [x0, y0, x1, y1] = area;
  const u = Math.min(1.7, Math.max(1.05, k * Math.max((x1 - x0) / 432, (y1 - y0) / 622)));
  const phase = phaseNow(doc);
  const moving = draft?.type === 'mark' ? draft.mark : null;
  const line = places => `M${places.map(p => toScreen(p).join()).join('L')}`;

  const symbolOf = m => (m.kind === 'units' && (m.unit || m.symbol)
    ? symbolUrl(m.unit ? unitOf(m.unit)?.symbol : m.symbol, m.side ?? sideOfStyle(doc, m.style) ?? 'player', tint(colourOf(doc, m), 0.45)) : null);

  function arrow(m, hit) {
    if (!m.to) return [];
    const all = stops(m);
    const [end, before] = [m.to, all.findLast(p => !same(p, m.to)) ?? m.at].map(toScreen);
    const turn = Math.atan2(end[1] - before[1], end[0] - before[0]) * 180 / Math.PI;
    const head = (m.dashed ? 4 : 6) * u * 0.4;
    return [s('path', { d: line(all), class: `line${m.dashed ? ' dashed' : ''}` }),
      s('path', { d: 'M0 0L10 5L0 10Z', class: 'tip', transform: `translate(${end}) rotate(${turn}) scale(${head}) translate(-6 -5)` }),
      s('path', { d: line(all), class: 'grab', ...hit })];
  }

  function arc(m, hit) {
    if (!m.to || m.via?.length !== 1) return [];
    const d = `M${toScreen(m.at)}Q${toScreen(m.via[0])} ${toScreen(m.to)}`;
    return [s('path', { d, class: 'arc' }), s('path', { d, class: 'grab', ...hit })];
  }

  function ring(m, hit, chosen) {
    const [cx, cy] = toScreen(m.at);
    const r = (m.r ?? 0) * k;
    return [s('circle', { cx, cy, r, class: `ring${m.dashed ? ' dashed' : ''}` }),
      s('circle', { cx, cy, r, class: `grab${chosen ? ' whole' : ''}`, ...hit })];
  }

  function units(m, hit) {
    const [x, y] = toScreen(m.at);
    const n = Math.min(60, Math.max(1, m.count ?? 1));
    const reach = (w, t) => s('rect', { x: x - Math.max(w, 26) / 2, y: y - Math.max(t, 26) / 2, width: Math.max(w, 26), height: Math.max(t, 26), class: 'reach', ...hit });
    if (m.unit || m.symbol) {
      const href = symbolOf(m);
      const wide = 42 * u;
      return [href && s('image', { href, x: x - wide / 2, y: y - wide / 2, width: wide, height: wide }),
        n > 1 && s('text', { x: x + 19 * u, y: y + 5 * u, class: 'small' }, `×${n}`),
        m.unit && !m.text && s('text', { x, y: y + 26 * u, 'text-anchor': 'middle', class: 'small' }, nameOf(m.unit)),
        reach(36 * u, 28 * u)];
    }
    const cols = Math.min(n, 4);
    const [w, t] = [(cols * 14 - 4) * u, (Math.ceil(n / cols) * 12 - 4) * u];
    return [Array.from({ length: n }, (_, i) => s('rect', { x: x - w / 2 + i % cols * 14 * u, y: y - t / 2 + Math.floor(i / cols) * 12 * u,
      width: 10 * u, height: 8 * u, class: 'counter' })), reach(w, t)];
  }

  function burst(m, hit) {   // a cloud on its stem, whose foot is at the mark's place
    const [x, y] = toScreen(m.at);
    return [s('rect', { x: x - 5 * u, y: y - 22 * u, width: 10 * u, height: 22 * u, class: 'burst', ...hit }),
      s('circle', { cx: x, cy: y - 38 * u, r: 20 * u, class: 'burst', ...hit })];
  }

  const words = (at, text, cls, hit) => { const [x, y] = toScreen(at); return s('text', { x, y, class: cls, ...hit }, text); };

  function shape(m, cls = '') {
    const chosen = !cls && sel?.type === 'mark' && sel.id === m.id;
    const colour = colourOf(doc, m);
    const hit = part => (cls ? {} : { 'data-hit': 'mark', 'data-id': m.id, ...(part && { 'data-part': part }) });
    const body = m.kind === 'label' ? words(m.at, m.text || t('mark.noText'), m.size === 'large' ? 'large' : 'small', hit())
      : { arrow, arc, ring, units, burst }[m.kind](m, hit(), chosen);
    const at = marksOf(doc).findIndex(it => it.id === m.id);
    return s('g', { class: `mark ${cls}${chosen ? ' sel' : ''}${showsIn(m, phase) ? '' : ' away'}`, 'data-ptr': !cls && at >= 0 ? pointer('marks', at) : null,
      style: `--c:${colour};--t:${tint(colour)};--u:${u}` },
    body, m.kind !== 'label' && m.text && words(m.text_at ?? m.at, m.text, 'small', hit('text')), m.title && s('title', {}, m.title));
  }

  // The selected mark is there in every phase, pale where it does not show, so that it never vanishes under the hand.
  const shown = marksOf(doc).filter(m => showsIn(m, phase) || (sel?.type === 'mark' && sel.id === m.id));
  const marks = shown.map(m => shape(moving?.id === m.id ? moving : m));
  if (moving && !markOf(doc, moving.id)) marks.push(shape(moving));

  function handles() {
    const m = sel?.type === 'mark' && (moving?.id === sel.id ? moving : markOf(doc, sel.id));
    if (!m) return [];
    const grip = (at, part, title) => handle(toScreen(at), square(toScreen(at), sel.part === part ? 'corner sel' : 'corner'),
      { 'data-hit': 'mark', 'data-id': m.id, 'data-part': part }, title);
    if (m.kind === 'ring') return m.r ? [grip([m.at[0] + m.r, m.at[1]], 'r', t('handle.ring'))] : [];
    if (m.kind !== 'arrow' && m.kind !== 'arc') return [];
    const all = stops(m);
    const mids = moving || m.kind === 'arc' || !m.to ? [] : all.slice(1).map((p, i) => {
      const [cx, cy] = toScreen(half(all[i], p));
      const long = Math.hypot(...[0, 1].map(axis => toScreen(all[i])[axis] - toScreen(p)[axis])) >= 60;
      return long && handle([cx, cy], s('circle', { cx, cy, r: 5, class: 'mid' }), { 'data-hit': 'mark', 'data-id': m.id, 'data-part': `mid:${i}` }, t('handle.bend.add'));
    });
    return [...mids, grip(m.at, 'at', t('handle.start')), ...(m.via ?? []).map((p, i) => grip(p, `via:${i}`, t('handle.bend'))), m.to && grip(m.to, 'to', t('handle.end'))];
  }

  // What a proposal adds or changes, and what it takes away.
  function ghosts() {
    if (!preview) return [];
    const next = marksOf(preview.doc);
    return [...next.filter(m => !same(m, markOf(doc, m.id)) && showsIn(m, phase)).map(m => shape(m, 'ghostmark')),
      ...marksOf(doc).filter(m => !next.some(it => it.id === m.id)).map(m => {
        const [x, y] = toScreen(m.at);
        return s('path', { d: `M${x - 9} ${y - 9}l18 18m0 -18l-18 18`, class: 'ghost gone' });
      })];
  }

  return { marks, handles: handles(), ghosts: ghosts(), colours: sideColours(doc) };
}
