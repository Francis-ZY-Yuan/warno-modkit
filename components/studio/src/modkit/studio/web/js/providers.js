// The AI settings dialog. A key goes to the server and never comes back: an empty key field keeps the saved one.
import * as api from './api.js';
import { h, button, choice } from './dom.js';
import { state, update } from './store.js';

const KINDS = [['anthropic', 'Anthropic'], ['openai', 'OpenAI-compatible']];

export function openProviders() {
  let list = state.providers.map(p => ({ ...p, saved: true }));
  const body = h('tbody');
  const problem = h('p', { class: 'bad', role: 'alert' });
  const cell = (p, name, label, props) => h('td', {}, h('input',
    { value: p[name] ?? '', oninput: e => { p[name] = e.target.value; }, spellcheck: 'false', 'aria-label': label, ...props }));

  const draw = () => body.replaceChildren(...list.map(p => h('tr', {},
    cell(p, 'id', 'Name', { required: true, readonly: p.saved }),
    h('td', {}, choice('', p.kind, KINDS, v => { p.kind = v; }, { 'aria-label': 'Type' })),
    cell(p, 'model', 'Model', { required: true }),
    cell(p, 'base_url', 'Address', { placeholder: 'default' }),
    cell(p, 'api_key', 'Key', { type: 'password', autocomplete: 'new-password', placeholder: p.cleared ? 'cleared when you save' : p.has_key ? 'saved, blank keeps it' : 'none' }),
    h('td', {}, p.has_key && !p.cleared && button('Clear key', () => { p.cleared = true; p.api_key = ''; draw(); })),
    h('td', { class: 'act' }, button('✕', () => { list = list.filter(x => x !== p); draw(); }, 'bare', { 'aria-label': `Remove ${p.id}` })))));

  async function save(event) {
    event.preventDefault();
    const sent = list.map(p => ({
      id: p.id.trim(), kind: p.kind, model: p.model.trim(), base_url: p.base_url?.trim() || null,
      ...((p.api_key || !p.saved || p.cleared) && { api_key: p.api_key ?? '' }),
    }));
    if (new Set(sent.map(p => p.id)).size !== sent.length) { problem.textContent = 'Two entries have the same name.'; return; }
    try {
      update({ providers: await api.saveProviders(sent) });
      dialog.close();
    } catch (error) { problem.textContent = error.message; }
  }

  const dialog = h('dialog', { onclose: () => dialog.remove() }, h('form', { onsubmit: save },
    h('h2', {}, 'AI settings'),
    h('p', { class: 'dim' }, 'Keys are kept on this computer and are never shown again.'),
    h('table', {}, h('thead', {}, h('tr', {}, ['Name', 'Type', 'Model', 'Address', 'Key', '', ''].map(t => h('th', {}, t)))), body),
    problem,
    h('div', { class: 'btns' },
      button('Add', () => { list.push({ id: '', kind: 'openai', model: '', base_url: '' }); draw(); }),
      h('button', { class: 'go' }, 'Save'), button('Cancel', () => dialog.close()))));
  draw();
  document.body.append(dialog);
  dialog.showModal();
}
