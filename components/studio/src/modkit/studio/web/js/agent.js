// The agent works in the modder's own program and reaches the studio through its MCP server. Here: what it left for
// the modder (proposals, replies), asked for every few seconds, and how to connect one.
import * as api from './api.js';
import { h, button, toast } from './dom.js';
import { state, updateQuietly, fail } from './store.js';
import { slip } from './popover.js';

const EVERY = 4000;       // ms between two looks
const RECENT = 5 * 60e3;  // ms: an agent that called this lately counts as connected

// {connected, name, seen}; null when the studio does not keep track.
const heard = said => said && { connected: Date.now() - Date.parse(said.last_seen ?? '') < RECENT, name: said.name, seen: said.last_seen };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

async function ask(request, missing) {
  try { return await request(); } catch (error) {
    if ([404, 405].includes(error.status)) return missing;
    return undefined;   // the server is busy or stopped: what is shown stays
  }
}

let asking = false;
export async function look() {
  if (asking || document.hidden) return;
  asking = true;
  const { opId, doc, talk: had } = state;
  const open = opId && doc;
  const [agent, talk, waiting, places, newOps] = await Promise.all([ask(api.agentStatus, null), ask(api.comments, null), open && ask(() => api.proposals(opId), null), open && ask(() => api.places(opId), null), !opId && ask(api.proposedOps, null)]);
  asking = false;
  const found = { agent: agent && heard(agent), talk: state.talk === had ? talk : undefined,   // not when a comment was saved meanwhile
    ...(open && state.opId === opId ? { waiting, places } : {}), ...(!opId && !state.opId ? { newOps } : {}) };
  const changes = Object.fromEntries(Object.entries(found).filter(([k, v]) => v !== undefined && !same(v, state[k])));
  if (Object.keys(changes).length) updateQuietly(changes);
}

export function keepLooking() {
  setInterval(look, EVERY);
  addEventListener('focus', look);
  document.addEventListener('visibilitychange', look);
  return look();
}

export const nameOf = author => (author === 'you' ? 'You' : `Your AI (${author.replace(/^ai:/, '')})`);

// ---- connecting one

let command = null;
export async function loadCommand() { command = await ask(api.agentCommand, null) ?? null; }

export async function copy(text, said) {
  try { await navigator.clipboard.writeText(text); toast(said, true); } catch { fail(new Error('The browser did not allow copying. Select the text and copy it.')); }
}

const SAYS = {
  connected: 'An agent has used this studio in the last few minutes.',
  idle: 'No agent has used this studio in the last few minutes.',
  unknown: 'This studio does not say whether an agent is connected.',
};

function snippet(name, where, text) {
  return h('section', {}, h('h5', {}, name), h('p', {}, where), h('pre', {}, text), button('Copy', () => copy(text, `Copied for ${name}.`)));
}

export function connectControl() {
  const { agent } = state;
  const now = !agent ? 'unknown' : agent.connected ? 'connected' : 'idle';
  const says = now === 'connected' && agent.name ? `${agent.name} has used this studio in the last few minutes.` : SAYS[now];
  const python = command?.command ?? '<checkout>\\.venv\\Scripts\\python.exe';
  const args = [...(command?.args ?? ['-m', 'modkit.studio.mcp_server']), ...(location.port && location.port !== '8765' ? ['--port', location.port] : [])];
  const desktop = `{\n  "mcpServers": {\n    "warno-studio": {\n      "command": ${JSON.stringify(python)},\n      "args": [${args.map(a => JSON.stringify(a)).join(', ')}]\n    }\n  }\n}`;
  const code = `claude mcp add --transport stdio warno-studio -- "${python}" ${args.join(' ')}`;
  slip('agent-about', 'agent',
    h('h3', {}, 'Connect an AI'),
    h('p', {}, 'Your own AI program reads the Operation and proposes changes. You talk to it there, or pin comments here for it to read. Nothing changes until you press Apply.'),
    h('p', { class: now === 'connected' ? 'ok' : 'dim' }, says),
    !command && h('p', { class: 'caution' }, 'Replace <checkout> with the folder of your warno-modkit checkout.'),
    snippet('Claude Desktop', 'Settings, Developer, Edit Config. Add this, then quit and reopen the app.', desktop),
    snippet('Claude Code', 'Run this once in a terminal.', code));
  return h('button', { type: 'button', id: 'agent', class: now, popovertarget: 'agent-about', 'data-key': 'agent', title: says },
    h('i', {}), now === 'connected' ? 'AI connected' : 'Connect an AI');
}
