// The page's words: a catalogue per language in i18n/, each a key and its text, and nothing else in the scripts. English
// is the source; a key another language lacks reads in English. What the server says is in server.<language>.json.
const KEY = 'studio.language';
// Each language by its tag: its own name for itself, and the game's dictionary that names the units in it.
export const LANGUAGES = { en: { name: 'English', game: 'US' }, 'zh-Hans': { name: '简体中文', game: 'SC' } };

const books = new Map();
let now = 'en';
let plural = new Intl.PluralRules('en');
let figures = new Intl.NumberFormat('en', { useGrouping: 'min2' });

async function read(language) {
  if (books.has(language)) return;
  const [page, server] = await Promise.all(['', 'server.'].map(async part => {
    const found = await fetch(`i18n/${part}${language}.json`);
    if (!found.ok) throw new Error(`${found.url} ${found.status}`);
    return found.json();
  }));
  books.set(language, { page, server });
}

// The language the modder chose, else the first of the browser's that there is, else English. Any Chinese reads the one there is.
function preferred() {
  let kept = null;
  try { kept = localStorage.getItem(KEY); } catch { /* storage blocked */ }
  if (kept in LANGUAGES) return kept;
  for (const tag of navigator.languages ?? []) {
    const base = tag.toLowerCase().split('-')[0];
    const found = Object.keys(LANGUAGES).find(x => x.toLowerCase().split('-')[0] === base);
    if (found) return found;
  }
  return 'en';
}

const heard = [];
export const onLanguage = then => { heard.push(then); };   // for what is drawn once, or read from the server in a language
export const language = () => now;
export const gameLanguage = () => LANGUAGES[now].game;

async function use(to) {
  await read(to);
  now = to;
  plural = new Intl.PluralRules(to);
  figures = new Intl.NumberFormat(to, { useGrouping: 'min2' });
  document.documentElement.lang = to;
  for (const then of heard) then();
}

export async function setLanguage(to) {
  await use(to);
  try { localStorage.setItem(KEY, to); } catch { /* it holds until a reload */ }
}

const textOf = (key, n) => {
  const found = books.get(now).page[key] ?? books.get('en').page[key];
  return typeof found === 'object' ? found[plural.select(n)] ?? found.other : found;
};
const shown = value => (typeof value === 'number' ? figures.format(value) : String(value ?? ''));
const PLACE = /\{(\w+)\}/;

export const has = key => key in books.get('en').page;

// The text of a key, with its {names} filled in from `values`. A text with a plural goes by the value `n`. A number is
// written as the language writes it; what is a name and only looks like a number, such as a game build, is given as a string.
export function t(key, values = {}) {
  return textOf(key, values.n)?.split(PLACE).map((part, i) => (i % 2 ? shown(values[part]) : part)).join('') ?? key;
}

// The same with elements among the values: an array, for h().
export const pieces = (key, values) => textOf(key, values.n).split(PLACE).map((part, i) => (i % 2 ? values[part] : part));

export const moment = (time, style) => new Date(time).toLocaleString(now, style);
export const listed = (items, type = 'conjunction') => new Intl.ListFormat(now, { type, style: type === 'unit' ? 'short' : 'long' }).format(items);

// ---- what the server says

// `i18n/server.en.json` has the messages as the server writes them, each with its id; the page finds the id and the values
// from the text. So a message kept in an old trial is read as well, and one the catalogue lacks stays as it was sent.
const exact = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const eitherCase = text => (/^[a-z]/i.test(text) ? `[${text[0].toLowerCase()}${text[0].toUpperCase()}]${exact(text.slice(1))}` : exact(text));
const VALUES = { n: '([\\d.,]+)', count: '([^\\s,]+)', unit: '([^\\s,]+)', transport: '([^\\s,]+)' };   // any other value is some text
let shapes = null;   // [id, what its English matches, the names of its values], in the order they are tried
const known = new Map();

// What wraps another message, {said}, goes first; then the most definite.
function shapesNow() {
  shapes ??= Object.entries(books.get('en').server).map(([id, text]) => {
    const parts = text.split(PLACE), names = parts.filter((_, i) => i % 2);
    const pattern = parts.map((part, i) => (i % 2 === 0 ? (i ? exact : eitherCase)(part) : VALUES[part] ?? '([\\s\\S]+?)'));
    return { id, names, wraps: names.includes('said'), fixed: parts.filter((_, i) => i % 2 === 0).join('').length,
      match: new RegExp(`^${pattern.join('')}$`) };
  }).sort((a, b) => b.wraps - a.wraps || b.fixed - a.fixed);
  return shapes;
}

// A message of the server by its id and values: {id, values}; null for one the catalogue does not have.
export function messageOf(text) {
  for (const { id, names, match } of shapesNow()) {
    const found = match.exec(text);
    if (found) return { id, values: Object.fromEntries(names.map((name, i) => [name, found[i + 1]])) };
  }
  return null;
}

// In the page's language, or null: a message, whose values may be messages too; a list of them; or "name: message".
function translated(text) {
  const found = messageOf(text);
  if (found) return books.get(now).server[found.id].split(PLACE).map((part, i) => (i % 2 ? told(found.values[part]) : part)).join('');
  const rows = text.split(', ').map(row => messageOf(row) && told(row));
  if (rows.length > 1 && rows.every(Boolean)) return rows.join(t('comma'));
  const at = text.indexOf(': ');
  const rest = at > 0 && translated(text.slice(at + 2));
  return rest ? t('edit.value', { what: told(text.slice(0, at)), value: rest }) : null;
}

// What the server said, in the page's language; as it was sent when the catalogue does not have it.
export function told(text) {
  if (now === 'en' || !text) return text;
  const key = `${now} ${text}`;
  if (!known.has(key)) known.set(key, translated(text) ?? text);
  return known.get(key);
}

// A message the server sends by its id and values rather than as text, such as a problem of the Workshop item
// (`modkit.core.workshop.PROBLEMS`, as `workshop.<id>`), in the page's language; null for an id the catalogue lacks.
// Its values are names and paths, given as they were sent.
export function toldBy(id, values = {}) {
  const text = books.get(now).server[id] ?? books.get('en').server[id];
  return text?.split(PLACE).map((part, i) => (i % 2 ? String(values[part] ?? '') : part)).join('') ?? null;
}

await read('en');
try { await use(preferred()); } catch (error) { console.error(error); await use('en'); }
