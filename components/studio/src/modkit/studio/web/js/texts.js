// Presentation: what the player reads. Each dictionary's tokens, with the languages side by side.
import { h, button, field, refresh, toast } from './dom.js';
import { state, edit, update } from './store.js';
import { put, pointer } from './patch.js';
import * as api from './api.js';
import { t } from './i18n.js';

const extra = new Set();   // languages given a column before any text has them

function languages(texts) {
  const used = Object.values(texts).flatMap(tokens => Object.values(tokens)).flatMap(said => Object.keys(said));
  return ['US', ...[...new Set([...used, ...extra])].filter(l => l !== 'US').sort()];
}

function tokenRow(dict, token, said, langs) {
  const ifThere = make => doc => (doc.texts[dict]?.[token] ? make(doc.texts[dict][token]) : null);
  const set = lang => typed => {
    if (!typed && lang === 'US') { toast(t('texts.needsUs')); return false; }
    edit(t('edit.text', { token, lang }), ifThere(now => {
      if (typed) return [put(now, lang, typed, 'texts', dict, token)];
      return lang in now ? [{ op: 'remove', path: pointer('texts', dict, token, lang) }] : null;
    }));
    return true;
  };
  const { sel } = state;
  const on = sel?.type === 'text' && sel.dict === dict && sel.token === token;
  return h('tr', { class: on && 'on', 'data-ptr': pointer('texts', dict, token) }, h('td', { class: 'key' }, token),
    langs.map(l => h('td', { 'data-ptr': pointer('texts', dict, token, l) }, field(`${dict}/${token}/${l}`, said[l], set(l),
      { area: true, placeholder: l === 'US' ? '' : t('texts.untranslated'), 'aria-label': `${token}, ${l}` }))),
    h('td', { class: 'act' }, button('✕', () => edit(t('edit.text.delete', { token }),
      ifThere(() => [{ op: 'remove', path: pointer('texts', dict, token) }])), 'bare', { 'aria-label': t('texts.delete', { token }) })));
}

// A field that adds what is typed in it.
const adder = (key, placeholder, add) => field(key, '', typed => (typed.trim() ? add(typed.trim()) : false),
  { placeholder, spellcheck: 'false', 'aria-label': placeholder });

const addToken = dict => token => {
  if (state.doc.texts[dict][token]) { toast(t('texts.there', { name: token })); return false; }
  // English is required, so a new text starts out reading as its own token.
  edit(t('edit.text.add', { token }), () => [{ op: 'add', path: pointer('texts', dict, token), value: { US: token } }]);
  return true;
};

function addDictionary(dict) {
  if (state.doc.texts[dict]) { toast(t('texts.there', { name: dict })); return false; }
  edit(t('edit.dict.add', { dict }), () => [{ op: 'add', path: pointer('texts', dict), value: {} }]);
  return true;
}

function addLanguage(lang) {
  extra.add(lang.toUpperCase());
  update();
  return true;
}

// The texts of an Operation written as code are in its package: read from there at each new version, and only shown.
let code = { at: null, texts: {} };
function readCode() {
  const at = `${state.opId} ${state.head}`;
  if (code.at === at) return;
  code = { at, texts: code.at?.startsWith(`${state.opId} `) ? code.texts : {} };
  api.codeTexts(state.opId).then(texts => { if (code.at === at) { code.texts = texts; update(); } }, () => {});   // the starter's still show
}

function drawCode(texts) {
  const langs = languages(texts);
  return [h('p', { class: 'dim' }, t('texts.code')),
    Object.entries(texts).map(([dict, tokens]) => [h('h3', {}, dict), h('table', {},
      h('tr', {}, [t('token'), ...langs].map((name, i) => h('th', { class: i === 0 && 'key' }, name))),
      Object.entries(tokens).map(([token, said]) => h('tr', {}, h('td', { class: 'key' }, token), langs.map(l => h('td', { class: 'said' }, said[l] ?? '')))))])];
}

let last = null;   // the selection already scrolled to
export function drawTexts(el) {
  const { texts } = state.doc;
  if (state.doc.implementation?.kind === 'code') {
    readCode();
    if (Object.keys(code.texts).length) { refresh(el, h('h2', {}, t('step.presentation')), drawCode(code.texts)); return; }
  }
  const langs = languages(texts);
  refresh(el, h('h2', {}, t('step.presentation')),
    !Object.keys(texts).length && h('p', { class: 'dim' }, t('texts.none')),
    Object.entries(texts).map(([dict, tokens]) => [
      h('h3', {}, dict),
      h('table', {}, h('tr', {}, [t('token'), ...langs, ''].map((name, i) => h('th', { class: i === 0 && 'key' }, name))),
        Object.entries(tokens).map(([token, said]) => tokenRow(dict, token, said, langs))),
      h('div', { class: 'add' }, adder(`${dict}-add`, t('texts.addToken'), addToken(dict)))]),
    h('h3', {}, t('texts.add')),
    h('div', { class: 'add' }, adder('add-dict', t('texts.addDict'), addDictionary),
      adder('add-lang', t('texts.addLang'), addLanguage)));
  if (state.sel !== last) el.querySelector('tr.on')?.scrollIntoView({ block: 'nearest' });
  last = state.sel;
}
