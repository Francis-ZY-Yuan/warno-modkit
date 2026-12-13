// Units as the game shows them: the name, the card picture and the symbol behind an id of the document. Everything here
// comes from the server, which reads it from the modder's install.
import * as api from './api.js';
import { h } from './dom.js';
import { update } from './store.js';
import { has, onLanguage, t } from './i18n.js';

const rows = new Map();   // id: its row of the API; null: there is no such unit, or it could not be read
const asked = new Set();
let symbols;              // the table of GET /symbols; null: not there
let due = false;

// Many answers come together; one redraw shows them all.
function soon() {
  if (due) return;
  due = true;
  setTimeout(() => { due = false; update(); }, 60);
}

export function remember(units) {
  for (const u of units) rows.set(u.id, u);
  return units;
}

// The unit's row; undefined until it is known, null for one the game does not have.
export function unitOf(id) {
  if (id && !rows.has(id) && !asked.has(id)) {
    asked.add(id);
    api.unit(id).then(u => remember([u]), error => {
      rows.set(id, null);
      if (error.status !== 404) setTimeout(() => { rows.delete(id); asked.delete(id); }, 10000);   // try again at a later draw
    }).finally(soon);
  }
  return rows.get(id);
}

onLanguage(() => { rows.clear(); asked.clear(); });   // the names come in the page's language

export const nameOf = id => unitOf(id)?.name ?? id;

function table() {
  if (symbols === undefined) {
    symbols = null;
    api.symbols().then(answer => { symbols = answer; soon(); }, () => {});
  }
  return symbols;
}

// The kinds of symbol there are, as [key, words]; none until they are read.
export const symbolKinds = () => Object.entries(table()?.icons ?? {}).map(([key, { label }]) => [key, has(`symbol.${key}`) ? t(`symbol.${key}`) : label]);

// The APP-6 symbol as a picture's address, or null. `side` is whose the unit is in the Operation: player or enemy.
// `ground`, a colour, fills the frame instead of its own: the plan draws a side in the Operation's style for it.
export function symbolUrl(symbol, side, ground) {
  if (!table()) return null;
  const frame = ground ? symbols.frames[side].replace(/fill="[^"]*"/, `fill="${ground}"`) : symbols.frames[side];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${symbols.view_box.join(' ')}">${frame}${symbols.icons[symbol]?.[side] ?? ''}</svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

// A text that names units by their ids, with the name the game gives each and the id small behind it. `ids` are those
// in the text.
export function readable(text, ids) {
  if (!ids?.length) return text;
  const longest = [...ids].sort((a, b) => b.length - a.length);   // an id may begin another
  return text.split(new RegExp(`\\b(${longest.join('|')})\\b`)).map((part, i) => {
    if (i % 2 === 0) return part;
    const name = nameOf(part);
    return name === part ? part : [name, ' ', h('small', { class: 'unitid' }, part)];
  });
}

// The card picture, or the words that there is none.
export const card = unit => h('span', { class: 'card' }, unit?.image
  ? h('img', { src: unit.image.replace(/^\//, ''), alt: '', loading: 'lazy', onerror: e => e.target.replaceWith(t('units.noPicture')) }) : t('units.noPicture'));

const words = kind => (has(`kind.${kind}`) ? t(`kind.${kind}`) : kind?.replaceAll('_', ' '));

// The symbol and what kind of unit it is, then the id: the line under a unit's name.
export function about(id, unit, side) {
  const url = unit && symbolUrl(unit.symbol, side);
  return h('span', { class: 'about' }, url && h('img', { class: 'symbol', src: url, alt: '' }),
    h('span', {}, unit ? [words(unit.kind), has(`alliance.${unit.side}`) ? t(`alliance.${unit.side}`) : unit.side].filter(Boolean).join(', ') : unit === null ? t('units.unknown') : t('reading')),
    h('small', {}, id));
}
