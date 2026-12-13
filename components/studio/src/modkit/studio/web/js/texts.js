// Presentation: what the player reads. Each dictionary's tokens, with the languages side by side.
import { h, button, field, refresh, toast } from './dom.js';
import { state, edit, update } from './store.js';
import { put, pointer } from './patch.js';

const extra = new Set();   // languages given a column before any text has them

function languages(texts) {
  const used = Object.values(texts).flatMap(tokens => Object.values(tokens)).flatMap(t => Object.keys(t));
  return ['US', ...[...new Set([...used, ...extra])].filter(l => l !== 'US').sort()];
}

function tokenRow(dict, token, t, langs) {
  const ifThere = make => doc => (doc.texts[dict]?.[token] ? make(doc.texts[dict][token]) : null);
  const set = lang => typed => {
    if (!typed && lang === 'US') { toast('The English text is required.'); return false; }
    edit(`Text ${token}, ${lang}`, ifThere(now => {
      if (typed) return [put(now, lang, typed, 'texts', dict, token)];
      return lang in now ? [{ op: 'remove', path: pointer('texts', dict, token, lang) }] : null;
    }));
    return true;
  };
  const { sel } = state;
  const on = sel?.type === 'text' && sel.dict === dict && sel.token === token;
  return h('tr', { class: on && 'on', 'data-ptr': pointer('texts', dict, token) }, h('td', { class: 'key' }, token),
    langs.map(l => h('td', { 'data-ptr': pointer('texts', dict, token, l) }, field(`${dict}/${token}/${l}`, t[l], set(l),
      { area: true, placeholder: l === 'US' ? '' : 'not translated', 'aria-label': `${token}, ${l}` }))),
    h('td', { class: 'act' }, button('✕', () => edit(`Delete text ${token}`,
      ifThere(() => [{ op: 'remove', path: pointer('texts', dict, token) }])), 'bare', { 'aria-label': `Delete ${token}` })));
}

// A field that adds what is typed in it.
const adder = (key, placeholder, add) => field(key, '', typed => (typed.trim() ? add(typed.trim()) : false),
  { placeholder, spellcheck: 'false', 'aria-label': placeholder });

const addToken = dict => token => {
  if (state.doc.texts[dict][token]) { toast(`${token} is already there.`); return false; }
  // English is required, so a new text starts out reading as its own token.
  edit(`Add text ${token}`, () => [{ op: 'add', path: pointer('texts', dict, token), value: { US: token } }]);
  return true;
};

function addDictionary(dict) {
  if (state.doc.texts[dict]) { toast(`${dict} is already there.`); return false; }
  edit(`Add dictionary ${dict}`, () => [{ op: 'add', path: pointer('texts', dict), value: {} }]);
  return true;
}

function addLanguage(lang) {
  extra.add(lang.toUpperCase());
  update();
  return true;
}

let last = null;   // the selection already scrolled to
export function drawTexts(el) {
  const { texts } = state.doc;
  const langs = languages(texts);
  refresh(el, h('h2', {}, 'Presentation'),
    !Object.keys(texts).length && h('p', { class: 'dim' }, 'No texts yet. The menu’s lines, the messages and the objectives go here, each with its translations. Add a dictionary below, or ask your agent to write them from the design.'),
    Object.entries(texts).map(([dict, tokens]) => [
      h('h3', {}, dict),
      h('table', {}, h('tr', {}, ['Token', ...langs, ''].map(t => h('th', { class: t === 'Token' && 'key' }, t))),
        Object.entries(tokens).map(([token, t]) => tokenRow(dict, token, t, langs))),
      h('div', { class: 'add' }, adder(`${dict}-add`, 'New token, then Enter', addToken(dict)))]),
    h('h3', {}, 'Add'),
    h('div', { class: 'add' }, adder('add-dict', 'New dictionary, then Enter', addDictionary),
      adder('add-lang', 'New language, such as SC', addLanguage)));
  if (state.sel !== last) el.querySelector('tr.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
