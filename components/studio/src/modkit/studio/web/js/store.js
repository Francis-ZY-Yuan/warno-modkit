// The one state, and the queue every change goes through. Views read `state` and are redrawn after `update`.
import * as api from './api.js';
import { toast } from './dom.js';
import { applied } from './patch.js';
import { saveChat } from './chats.js';

export const fresh = () => ({
  doc: null, head: null, checks: null, checking: false, opId: null, tab: 'map', sel: null,
  chat: [], asking: false, preview: null, buildResult: null, building: false,
});

export const state = {
  ...fresh(), status: null, maps: [], ops: [], providers: [], provider: null, saving: 0, commenting: false,
  layers: { Zones: true, Points: true, Units: true, Arrivals: true, 'Playable area': true },
};

let draw = () => {};
let due = false;
let pressed = false;
export const onDraw = fn => { draw = fn; };

function redraw() {
  if (!due || pressed) return;
  due = false;
  draw();
}

// Leaving a field saves it, and the press that left it may be on a button: no redraw until the button has had its
// click. The map redraws while it is dragged, and a list that drops down may keep the release to itself.
const release = () => setTimeout(() => { pressed = false; redraw(); });
addEventListener('pointerdown', e => { pressed = !e.target.closest('svg, select'); }, true);
addEventListener('pointerup', release, true);
addEventListener('pointercancel', release, true);
addEventListener('blur', e => { if (e.target === window) release(); });

export function update(changes = {}) {
  Object.assign(state, changes);
  if (changes.chat && changes.opId === undefined && state.opId) saveChat(state.opId, state.chat);
  if (due) return;
  due = true;
  setTimeout(redraw);   // after the focus has reached the next field
}

export const select = (sel, tab) => update(tab ? { sel, tab } : { sel });

export const fail = error => { console.error(error); toast(error.message); };

// A hand edit shows at once and is sent in the background, one after another; the answer to the last one waiting replaces what is shown.
let chain = Promise.resolve();
let line = 0;          // goes up when a change fails: edits queued behind it were built on it and are dropped
let serverMade = 0;    // changes under way whose result only the server knows (an applied proposal, a restore)

export const settled = () => chain;
addEventListener('beforeunload', e => { if (state.saving) e.preventDefault(); });

// The checks take seconds, so they run after a change and never hold one up: one run at a time, and again when the
// document moved on meanwhile. The results shown stay until the new ones are there.
let running = false;
export async function runChecks() {
  if (running || state.saving || !state.doc) return;
  running = true;
  const { opId, head } = state;
  const still = () => state.opId === opId && state.head === head && !state.saving;
  update({ checking: true });
  try {
    const done = await api.checks(opId);
    update({ status: { ...state.status, checks_ready: true } });
    if (still() && done.head === head) update({ checks: done.results });
  } catch (error) {
    if (still()) fail(error);
  }
  running = false;
  update({ checking: false });
  if (!still()) runChecks();
}

function queue(opId, request) {
  const mine = line;
  const here = () => state.opId === opId;
  update({ saving: state.saving + 1 });
  const run = chain.then(async () => {
    if (mine !== line) return false;
    try {
      const { doc, head } = await request();
      if (here()) update(state.saving === 1 ? { doc, head } : { head });
      return true;
    } catch (error) {
      line += 1;
      fail(error);
      const now = here() && await api.getOp(opId).catch(fail);
      if (now && here()) update({ doc: now.doc, head: now.head });
      return false;
    }
  }).finally(() => {
    update({ saving: state.saving - 1 });
    runChecks();
  });
  chain = run;
  return run;
}

// A change the server makes. `request(opId)` sends it. Resolves to whether it was made.
export function change(request) {
  const { opId } = state;
  serverMade += 1;
  return queue(opId, () => request(opId)).finally(() => { serverMade -= 1; });
}

// A hand edit: `make(doc)` returns the patch, or nothing when what it would edit is gone.
export function edit(message, make) {
  if (serverMade) { toast('Wait for the change under way to finish, then try again.'); update(); return; }
  const { opId, doc } = state;
  const steps = make(doc);
  if (!steps?.length) return;
  // A proposal is shown against the document it was made for, so an edit takes it off the map.
  update({ doc: applied(doc, steps), preview: null });
  queue(opId, () => api.patch(opId, steps, message));
}
