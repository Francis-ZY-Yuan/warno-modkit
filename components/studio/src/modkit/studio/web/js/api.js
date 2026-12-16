// The HTTP API, one function per route.
import { gameLanguage, t } from './i18n.js';

// The key the studio made at its start (modkit.studio.access): it comes once, in the address the studio opens, and is
// kept for this address only, out of the address bar. Without it the studio answers nothing but its pictures.
const KEPT = 'studio.key';
const given = new URLSearchParams(location.search).get('key');
if (given) {
  localStorage.setItem(KEPT, given);
  window.history.replaceState(window.history.state, '', location.pathname + location.hash);   // this module's own `history` is a route
}
const key = () => localStorage.getItem(KEPT) ?? '';

async function call(method, path, body) {
  let res;
  try {
    res = await fetch(`api${path}`, {
      method,
      headers: body === undefined ? { 'X-Studio-Key': key() } : { 'X-Studio-Key': key(), 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error(t('api.down'));
  }
  const data = await res.json().catch(() => null);
  if (res.status === 401) throw Object.assign(new Error(t('api.key')), { status: 401 });
  if (!res.ok) {
    const why = data?.error ?? data?.detail;
    const text = typeof why === 'string' ? why : why ? JSON.stringify(why) : `${method} ${path}: ${res.status}`;
    throw Object.assign(new Error(text), { status: res.status });
  }
  return data;
}

const op = id => `/ops/${encodeURIComponent(id)}`;

export const status = () => call('GET', '/status');
export const maps = () => call('GET', '/maps');
// With `roads`: the game's own map; else the satellite picture.
export const pictureUrl = (id, roads) => `api/maps/${encodeURIComponent(id)}/${roads ? 'picture?kind=Minimap' : 'picture?kind=Preview'}`;
export const cuts = (id, layout) => call('GET', `/maps/${encodeURIComponent(id)}/cuts?layout=${encodeURIComponent(layout ?? '')}`);   // '': the map's first
export const stockZones = id => call('GET', `${op(id)}/stock-zones`);
export const unit = id => call('GET', `/units/${encodeURIComponent(id)}?lang=${gameLanguage()}`);
export const symbols = () => call('GET', '/symbols');
export const units = () => call('GET', `/units?limit=5000&lang=${gameLanguage()}`);   // all of them
export const unitFacets = () => call('GET', `/units/facets?lang=${gameLanguage()}`);
export const ops = () => call('GET', '/ops');
export const createOp = (name, map) => call('POST', '/ops', { name, map });
export const getOp = id => call('GET', op(id));
export const renameOp = (id, name) => call('POST', `${op(id)}/rename`, { name });
export const deleteOp = id => call('DELETE', op(id));
export const patch = (id, steps, message) => call('POST', `${op(id)}/patch`, { patch: steps, message, author: 'hand' });
export const checks = id => call('GET', `${op(id)}/checks`);
export const loop = id => call('GET', `${op(id)}/pipeline`);
export const trial = (id, n) => call('GET', `${op(id)}/pipeline/trials/${n}`);
export const buildTrial = (id, agreed) => call('POST', `${op(id)}/pipeline/build`, agreed && { run_code: agreed });   // agreed: the digest of the code the modder was shown
export const installTrial = id => call('POST', `${op(id)}/pipeline/install`);
export const debriefTrial = (id, report) => call('POST', `${op(id)}/pipeline/debrief`, report);
export const diagnoseTrial = id => call('POST', `${op(id)}/pipeline/diagnose`, {});
export const recordDraft = (id, n) => call('GET', `${op(id)}/pipeline/record-draft?n=${n}`);
export const saveRecord = (id, n, text) => call('POST', `${op(id)}/pipeline/record`, { n, text });
export const codeTexts = id => call('GET', `${op(id)}/code/texts`);
export const workflow = id => call('GET', `${op(id)}/workflow`);
export const importStoryboard = spec => call('POST', '/ops/import-storyboard', spec);
// The authoring page opens in a tab of its own, which sends no key: a ticket, good for one load, stands for it.
export const authoringTicket = id => call('POST', `${op(id)}/authoring-page/ticket`);   // and whether it can be made
export const authoringUrl = (id, ticket) => `api${op(id)}/authoring-page?ticket=${encodeURIComponent(ticket)}`;
export const history = id => call('GET', `${op(id)}/history`);
export const restore = (id, sha) => call('POST', `${op(id)}/restore`, { sha });
export const proposals = id => call('GET', `${op(id)}/ai/proposals`);
export const applyProposal = (id, pid) => call('POST', `${op(id)}/ai/proposals/${encodeURIComponent(pid)}/apply`);
export const discardProposal = (id, pid) => call('DELETE', `${op(id)}/ai/proposals/${encodeURIComponent(pid)}`);
export const proposedOps = () => call('GET', '/proposed-ops');
export const examples = () => call('GET', '/examples');
export const copyExample = id => call('POST', `/examples/${encodeURIComponent(id)}/copy`);
export const acceptOp = pid => call('POST', `/proposed-ops/${encodeURIComponent(pid)}/accept`);
export const discardOp = pid => call('DELETE', `/proposed-ops/${encodeURIComponent(pid)}`);
export const places = id => call('GET', `${op(id)}/places`);
export const notHere = (id, name) => call('POST', `${op(id)}/places/not-here`, { name });
export const comments = () => call('GET', '/comments');
export const addComment = comment => call('POST', '/comments', comment);
export const changeComment = (id, to) => call('PATCH', `/comments/${encodeURIComponent(id)}`, to);
export const replyTo = (id, text) => call('POST', `/comments/${encodeURIComponent(id)}/replies`, { author: 'you', text });
export const agentStatus = () => call('GET', '/agent/status');
export const agentCommand = () => call('GET', '/agent/command');
export const deleteComment = id => call('DELETE', `/comments/${encodeURIComponent(id)}`);
