// The trial loop of the open Operation: what the server last said of it, its steps, and the report while it is written.
// build.js draws it. Every step is a commit, so the document's version moves with each one and the page follows it.
import * as api from './api.js';
import { state, update, updateQuietly, runChecks, settled } from './store.js';
import { look } from './agent.js';
import { t, told } from './i18n.js';

const EVERY = 4000;     // ms between two looks at the trials
const WHILE_BUSY = 1000;

export const STEPS = ['build', 'install', 'play', 'debrief', 'diagnose'];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- what the server says

// The document's version moved without the page: take the new one. A trial's own commits leave the document as it is.
async function follow(opId) {
  await settled();
  if (state.opId !== opId || state.saving) return;
  const now = await api.getOp(opId);
  if (state.opId !== opId || state.saving || now.head === state.head) return;
  if (same(now.doc, state.doc)) {
    update({ head: now.head });
    if (!state.checks) runChecks();
  } else {
    update({ doc: now.doc, head: now.head });
    runChecks();
  }
  look();   // the proposals moved to the new version too
}

async function take(opId, loop) {
  if (state.opId !== opId) return;
  // Other tabs show only its game build, in the bar, and what the mod holds, in the forces.
  if (!same(loop, state.loop)) (['build', 'forces'].includes(state.tab) ? update : updateQuietly)({ loop });
  if (loop.head !== state.head) await follow(opId);
}

let asking = false;
export async function loadLoop() {
  const { opId, doc } = state;
  if (asking || !opId || !doc) return;
  asking = true;
  try {
    await take(opId, await api.loop(opId));
  } catch (error) {
    if (error.status === 404 && state.opId === opId && state.loop === undefined) update({ loop: null });
  } finally { asking = false; }   // any other failure: the server is busy or stopped, and what is shown stays
}

let looked = 0;
export function watchLoop() {
  setInterval(() => {
    const busy = state.stepping || state.loop?.running;
    if (document.hidden || Date.now() - looked < (busy ? WHILE_BUSY : EVERY) - 50) return;
    looked = Date.now();
    loadLoop();
  }, WHILE_BUSY);
}

// ---- the steps

// One step, start to end. Its panel stays in sight until the modder goes on, so its result is read; what went wrong is
// said there too. Resolves to whether the server took it.
async function step(name, request) {
  const { opId } = state;
  if (state.stepping) return false;
  update({ stepping: { step: name, since: new Date().toISOString() }, step: name, trouble: null, viewing: null });
  try {
    await settled();   // an edit still on its way belongs in what is built
    const loop = await request(opId);
    if (state.opId === opId) { update({ loop, stepping: null }); await follow(opId); }
    return true;
  } catch (error) {
    if (state.opId === opId) {
      update({ stepping: null, trouble: error.status === 409 ? t('trial.notStarted', { why: told(error.message) }) : told(error.message) });
      loadLoop();
    }
    return false;
  }
}

// An Operation written as code is a program: building runs it. The modder is asked the first time and whenever the code has
// changed since, and what they agree to is the code as it was shown to them.
export const toAgree = () => { const code = state.loop?.code; return code && !code.problem && !code.approved ? code : null; };
// What keeps that program in (code_box.py), and what does not: in the words of both places that ask.
export const bounds = code => (code.confined
  ? [t('code.confined'), t('code.confined.still')]
  : [t('code.unconfined')]);
export async function build() {
  const code = toAgree();
  if (code && !confirm([t('code.ask'), ...bounds(code), code.files.join('\n'), t('code.ask.run')].join('\n\n'))) return false;
  return step('build', opId => api.buildTrial(opId, code?.digest));
}
export const install = () => step('install', api.installTrial);
export const collect = () => step('diagnose', api.diagnoseTrial);

// ---- a knowledge record of a reported play: drafted by the server, mended by the modder, kept in the Studio's folder

const records = new Map();   // `${opId}.${n}` -> { id, text, folder, path?, trouble? }
const recordKey = trial => `${state.opId}.${trial.n}`;
export const recordOf = trial => records.get(recordKey(trial));
export async function draftRecord(trial) {
  const key = recordKey(trial);
  try {
    records.set(key, await api.recordDraft(state.opId, trial.n));
  } catch (error) {
    records.set(key, { trouble: told(error.message) });
  }
  update();
}
export async function keepRecord(trial) {
  const record = recordOf(trial);
  if (!record?.text) return;
  try {
    Object.assign(record, { path: (await api.saveRecord(state.opId, trial.n, record.text)).path, trouble: null });
  } catch (error) {
    record.trouble = told(error.message);
  }
  update();
}

export async function saveReport() {
  const { trial } = state.loop;
  const key = keyOf(trial);
  if (await step('debrief', opId => api.debriefTrial(opId, draft(trial)))) forget(key);
}

// ---- where the trial stands

export const status = (trial, name) => trial?.steps[name]?.status ?? 'todo';
export const used = trial => status(trial, 'install') === 'ok' || status(trial, 'debrief') === 'ok';

// The one thing to do next: a step, or 'again' when this trial has told all it can.
export function nextStep({ trial, changed }) {
  if (status(trial, 'build') !== 'ok' || (changed && !used(trial))) return 'build';
  if (!used(trial)) return 'install';
  if (status(trial, 'debrief') !== 'ok') return 'play';
  if (status(trial, 'diagnose') !== 'ok' && trial.steps.debrief.outcome !== 'clean') return 'diagnose';
  return 'again';
}

// ---- an earlier trial, read only

const read = new Map();   // `${opId} ${n}`: a trial that is over does not change
export const viewed = () => (state.viewing === null ? null : read.get(`${state.opId} ${state.viewing}`));

export async function view(n) {
  const { opId } = state;
  if (n === state.loop.trial?.n) { update({ viewing: null, step: null, trouble: null }); return; }
  const key = `${opId} ${n}`;
  try {
    if (!read.has(key)) read.set(key, await api.trial(opId, n));
    if (state.opId === opId) update({ viewing: n, step: null, trouble: null });
  } catch (error) { if (state.opId === opId) update({ trouble: told(error.message) }); }
}

// ---- the report while it is written: kept in this browser, since the modder goes back and forth between it and the game

const keyOf = trial => `studio.debrief.${state.opId}.${trial.n}.${trial.steps.build.at}`;
const drafts = new Map();

// The report so far: what is written here, else what was saved, else blank.
export function draft(trial) {
  const key = keyOf(trial);
  if (!drafts.has(key)) {
    let kept = null;
    try { kept = JSON.parse(localStorage.getItem(key)); } catch { /* storage blocked, or not ours */ }
    const { reached_menu = 'unknown', loaded = 'unknown', played_to_end = 'unknown', lines = [], error_text = '', text = '' } =
      kept ?? trial.steps.debrief ?? {};
    const told = new Map(lines.map(l => [l.id, l]));
    drafts.set(key, { reached_menu, loaded, played_to_end, error_text, text,
      lines: trial.sheet.lines.map(({ id }) => ({ id, seen: told.get(id)?.seen ?? 'not_watched', note: told.get(id)?.note ?? '' })) });
  }
  return drafts.get(key);
}

// `part` is the report or one of its lines.
export function write(trial, part, key, value) {
  part[key] = value;
  try { localStorage.setItem(keyOf(trial), JSON.stringify(draft(trial))); } catch { /* it still holds until a reload */ }
}

function forget(key) {
  drafts.delete(key);
  try { localStorage.removeItem(key); } catch { /* storage blocked */ }
}
