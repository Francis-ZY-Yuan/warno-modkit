// The Build tab: one trial after another. Build the mod, install it, play it, say what happened, find out why. The
// modder starts the game and plays; the studio never does.
import { h, button, refresh } from './dom.js';
import { state, select, update } from './store.js';
import { clock, locate } from './doc.js';
import { copy } from './agent.js';
import { readable } from './units.js';
import { STEPS, build, bounds, toAgree, collect, draft, install, nextStep, saveReport, status, used, view, viewed, write } from './pipeline.js';

const NAMES = { build: 'Build', install: 'Install', play: 'Play', debrief: 'Debrief', diagnose: 'Diagnose' };
const DOING = { build: 'Building and running the gates', install: 'Installing', debrief: 'Saving the report', diagnose: 'Collecting diagnostics' };
const OUTCOMES = { menu: ['Not in the menu', 'bad'], load: ['Did not load', 'bad'], stopped: ['Stopped early', 'bad'],
  trouble: ['Trouble', 'caution'], clean: ['Played clean', 'ok'], unclear: ['Unclear', 'dim'] };
const GROUPS = { load: 'Does it load', deployment: 'Deployment', start: 'At the start', objective: 'The objective',
  beat: 'What happens, in order', ending: 'How it ends' };
const SEEN = [['seen', 'Seen'], ['not_seen', 'Not seen'], ['wrong', 'Wrong']];
const QUESTIONS = [['reached_menu', 'Was it in the Operations menu?'], ['loaded', 'Did the battle load?'], ['played_to_end', 'Did you play to the end?']];
const VERDICTS = { true: ['Pass', 'ok'], false: ['Fail', 'bad'], null: ['Note', 'dim'] };

const when = time => new Date(time).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
const plain = text => text.replace(/\s*\[\[[a-z0-9-]+\]\]/g, '');   // a record's ID is for the agent, not for the player
const many = (n, name) => `${n} ${name}${n === 1 ? '' : 's'}`;
const size = bytes => (bytes < 1024 ? `${bytes} B` : bytes < 1024 ** 2 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`);
const at = line => line.at_s !== null && h('span', { class: 'at' }, clock(line.at_s));

// What the modder unfolded stays so over a redraw.
const unfolded = new Set();
const fold = (key, title, ...content) => h('details', { open: unfolded.has(key),
  ontoggle: e => (e.target.open ? unfolded.add(key) : unfolded.delete(key)) }, h('summary', { 'data-key': `fold-${key}` }, title), content);

// ---- rows of a verdict and a message: the gates' log, the install's checks, the findings

// Leads to what `where` names. Only for the trial at hand: an earlier one was built from another version.
function placeLink(where, key) {
  const there = viewed() ? null : locate(state.doc, where);
  return there && button(there.sel?.id ?? there.sel?.token ?? 'Show it', () => select(there.sel, there.tab ?? 'map'), '',
    { title: `Go to ${where}`, 'data-key': key });
}

const verdictRows = (rows, key) => rows.length > 0 && h('table', { class: 'verdicts' }, rows.map((r, i) => {
  const [word, cls] = VERDICTS[r.ok];
  return h('tr', {}, h('td', { class: cls }, word), h('td', {}, r.gate && h('span', { class: 'dim' }, `${r.gate}: `), plain(r.message),
    r.records?.length > 0 && h('div', { class: 'dim' }, `Records: ${r.records.join(', ')}`)), h('td', {}, placeLink(r.where, `${key}-${i}`)));
}));

// Failures in sight; the rest behind a fold.
function verdicts(rows, key, good) {
  const of = ok => rows.filter(r => r.ok === ok);
  const [passed, notes] = [of(true), of(null)];
  const title = [passed.length > 0 && `${passed.length} ${good}`, notes.length > 0 && many(notes.length, 'note')].filter(Boolean).join(', ');
  return [verdictRows(of(false), key), title && fold(key, title, verdictRows([...passed, ...notes], `${key}-rest`))];
}

// ---- the panels, one for each step: {body, act}. `act` is the step's own button, when it can be pressed at all.

function buildPanel(trial, { changed, old }) {
  const done = trial?.steps.build;
  const act = !old && button(!done ? 'Build the mod' : used(trial) ? 'Start next trial' : 'Build again', build, '', { 'data-key': 'build' });
  const code = !old && toAgree();
  const asks = code && h('div', { class: 'notice' }, h('p', {}, h('b', {}, 'Building runs this Operation’s own code on your computer.'), ' It is new, or has changed since you last agreed to run it. Read it first, or be sure you trust who wrote it.'),
    bounds(code).map(line => h('p', {}, line)),
    fold('code-files', many(code.files.length, 'file'), h('ul', {}, code.files.map(f => h('li', {}, f)))));
  if (!done) return { act, body: [asks, h('p', {}, 'Runs every gate on the Operation as it is now, then makes the mod folder and the play sheet. It can take some minutes. Nothing is installed yet.')] };
  const failed = done.log.filter(r => r.ok === false).length;
  return { act, body: [asks,
    h('p', { class: done.status === 'ok' ? 'ok' : 'bad' }, done.status === 'ok'
      ? `Built for game version ${trial.game_build ?? 'unknown'}: ${many(done.files.length, 'file')}, and no gate failed.`
      : `The build failed, with ${many(failed, 'thing')} to fix. Fix them by hand or ask your agent, then build again.`),
    done.status === 'ok' && !trial.verified && h('p', { class: 'caution' }, 'The kit has not been played clean on this game version, so a passing gate is provisional until you have played the mod.'),
    changed && h('p', { class: 'caution' }, 'The Operation has changed since this build.'),
    verdicts(done.log, 'gates', 'passed'),
    done.files.length > 0 && fold('built-files', 'Files in the mod', h('ul', {}, done.files.map(f => h('li', {}, f))))] };
}

function installPanel(trial, { changed, old, installedAt }) {
  const done = trial.steps.install;
  const act = !old && !changed && button(done ? 'Install again' : `Install trial ${trial.n}`, install, '', { 'data-key': 'install' });
  const before = [h('p', {}, 'Close WARNO first. This copies ', h('b', {}, trial.sheet.mod_folder), ' into WARNO’s mod folder on this computer and switches it on. It does not start the game.'),
    changed && h('p', { class: 'caution' }, 'The Operation has changed since this build. Build again to install it as it is now.')];
  if (!done) return { act, body: old ? h('p', { class: 'dim' }, 'This trial was not installed.') : before };
  if (done.status !== 'ok') {
    return { act, body: [h('p', { class: 'bad' }, done.gates.some(r => r.ok === false) ? 'Not installed: the check beside your other mods failed.' : 'Not installed.'),
      verdicts(done.gates, 'beside', 'passed'), h('pre', {}, done.log.join('\n')), !old && before] };
  }
  const bytes = done.files.reduce((sum, f) => sum + f.size, 0);
  return { act, body: [
    h('p', { class: 'ok' }, `Installed and switched on, ${when(done.at)}.${done.replaced ? ' It replaced the copy that was there.' : ''}`),
    h('dl', { class: 'facts' },
      h('dt', {}, 'Written to'), h('dd', {}, h('code', {}, installedAt ?? done.folder),
        fold('installed-files', `${many(done.files.length, 'file')}, ${size(bytes)}`,
          h('table', {}, done.files.map(f => h('tr', {}, h('td', {}, f.path), h('td', { class: 'num' }, size(f.size))))))),
      done.other_files.length > 0 && [h('dt', {}, 'Also changed'), h('dd', {}, `${done.other_files.join(', ')}, beside the mod folders: the list of mods that are on${done.other_files.length > 1 ? ', and its backup' : ''}.`)],
      h('dt', {}, 'Mods now on'), h('dd', {}, done.active.join(', ') || 'None'),
      installedAt && [h('dt', {}, 'To remove it'), h('dd', {}, 'Switch it off in the Mod Center, or close WARNO and delete the folder above. ',
        button('Copy its path', () => copy(installedAt, 'Path copied.'), '', { 'data-key': 'copy-folder' }))]),
    verdicts(done.gates, 'beside', 'passed beside your other mods')] };
}

const grouped = (lines, draw) => lines.map((line, i) => [line.group !== lines[i - 1]?.group && h('h5', {}, GROUPS[line.group] ?? line.group), draw(line, i + 1)]);

function sheetLine(trial, line, n, old) {
  const told = old ? null : draft(trial).lines.find(l => l.id === line.id);
  const tick = told && h('input', { type: 'checkbox', checked: told.seen === 'seen', 'data-key': `tick-${line.id}`,
    onchange: e => { write(trial, told, 'seen', e.target.checked ? 'seen' : 'not_watched'); update(); } });
  return h('div', { class: 'look' }, h('label', {}, tick ?? `${n}.`, h('b', {}, line.title, at(line))), h('p', {}, readable(plain(line.watch), line.units)),
    h('ul', { class: 'dim' }, line.readings.map(r => h('li', {}, plain(r)))));
}

function playPanel(trial, { old }) {
  const { sheet } = trial;
  return { body: [
    !old && h('p', {}, status(trial, 'install') === 'ok'
      ? 'Start WARNO yourself and play the Operation once, with this sheet beside you. Tick what you see: the ticks carry over to the debrief.'
      : 'Install this trial first. Then start WARNO yourself and play it with this sheet beside you.'),
    h('article', { class: 'paper playsheet' },
      h('div', { class: 'top' }, h('h3', {}, `${sheet.title}: play sheet, trial ${trial.n}`), button('Print', () => print(), '', { 'data-key': 'print' })),
      h('p', { class: 'dim' }, `Built for game version ${trial.game_build ?? 'unknown'}. Times count from ${sheet.clock}.`),
      h('ol', {}, h('li', {}, 'Start WARNO. In the Mod Center, ', h('b', {}, sheet.mod_folder), ' is on and every Gameplay mod is off.'),
        h('li', {}, 'If it asks to relaunch the game, don’t accept: a Gameplay mod is still on. Switch it off and start again.'),
        h('li', {}, `Open Operations and pick “${sheet.title}”.`),
        h('li', {}, 'If an error box appears, copy its text word for word. If WARNO stops working, close the box without sending.')),
      grouped(sheet.lines, (line, n) => sheetLine(trial, line, n, old)))] };
}

// Buttons of which one or none is on: pressing the one that is on takes the answer back.
const answer = (key, name, options, value, blank, set) => h('span', { class: 'choose', role: 'group', 'aria-label': name }, options.map(([id, text]) =>
  button(text, () => { set(value === id ? blank : id); update(); }, value === id ? 'on' : '', { 'data-key': `${key}-${id}`, 'aria-pressed': String(value === id) })));

// Saved at every key, so a redraw or a reload loses nothing.
const words = (tag, trial, part, key, dataKey, props) => h(tag, { ...props, value: part[key], maxlength: 4000, 'data-key': dataKey,
  oninput: e => write(trial, part, key, e.target.value) });

function reportRead(trial, saved) {
  const titles = new Map(trial.sheet.lines.map(l => [l.id, l.title]));
  const said = { yes: 'Yes', no: 'No', unknown: 'Not answered', not_watched: 'Not watched', ...Object.fromEntries(SEEN) };
  const colour = { yes: 'ok', seen: 'ok', no: 'bad', wrong: 'bad', not_seen: 'bad' };
  const line = (text, value, note) => h('tr', {}, h('td', {}, text), h('td', { class: colour[value] ?? 'dim' }, said[value]), h('td', {}, note));
  return [h('table', {}, QUESTIONS.map(([key, text]) => line(text, saved[key], '')), saved.lines.map(l => line(titles.get(l.id) ?? l.id, l.seen, l.note))),
    saved.error_text && [h('h5', {}, 'The error box read'), h('pre', {}, saved.error_text)],
    saved.text && [h('h5', {}, 'Anything else'), h('p', { class: 'asis' }, saved.text)]];
}

function debriefPanel(trial, { old }) {
  const saved = trial.steps.debrief;
  if (old && !saved) return { body: h('p', { class: 'dim' }, 'No report was made for this trial.') };
  const result = saved && h('p', { class: OUTCOMES[saved.outcome][1] }, `${OUTCOMES[saved.outcome][0]}. Reported ${when(saved.at)}.`);
  if (old) return { body: [result, reportRead(trial, saved)] };
  const report = draft(trial);
  const told = new Map(report.lines.map(l => [l.id, l]));
  return {
    act: button(saved ? 'Save the new report' : 'Save the report', saveReport, '', { 'data-key': 'debrief' }),
    body: [result,
      h('p', { class: 'dim' }, `Leave blank what you didn’t watch: a blank is better than a guess.${saved ? ' A new report clears the diagnostics collected for the last one.' : ''}`),
      h('div', { class: 'asked' }, QUESTIONS.map(([key, text]) => h('div', {}, h('span', {}, text),
        answer(key, text, [['yes', 'Yes'], ['no', 'No']], report[key], 'unknown', v => write(trial, report, key, v))))),
      h('div', { class: 'asked' }, grouped(trial.sheet.lines, line => {
        const part = told.get(line.id);
        return h('div', {}, h('span', {}, line.title, at(line), h('small', { class: 'dim' }, readable(plain(line.watch), line.units))),
          answer(`seen-${line.id}`, line.title, SEEN, part.seen, 'not_watched', v => write(trial, part, 'seen', v)),
          words('input', trial, part, 'note', `note-${line.id}`, { placeholder: 'Note', 'aria-label': `Note on: ${line.title}` }));
      })),
      h('label', { class: 'free' }, 'The text of any error box, word for word', words('textarea', trial, report, 'error_text', 'error-text')),
      h('label', { class: 'free' }, 'Anything else you noticed', words('textarea', trial, report, 'text', 'report-text'))] };
}

// Filled by itself, here and on the Implementation page: news of the agent must not redraw a report being written.
export const agentLine = h('p', { class: 'dim' });
export function drawAgentLine() {
  const { agent } = state;
  const ago = Math.round((Date.now() - Date.parse(agent?.seen ?? '')) / 60e3);
  const text = !agent ? 'This studio does not say when an agent last called.'
    : Number.isNaN(ago) ? 'No agent has called since the studio started. “Connect an AI” in the top bar says how.'
      : `${agent.name || 'An agent'} was last seen ${ago < 1 ? 'less than a minute' : ago < 60 ? many(ago, 'minute') : many(Math.round(ago / 60), 'hour')} ago.`;
  if (agentLine.textContent !== text) agentLine.textContent = text;
}

function diagnosePanel(trial, { old }) {
  const done = trial.steps.diagnose;
  if (old && !done) return { body: h('p', { class: 'dim' }, 'No diagnostics were collected for this trial.') };
  const ask = `In the WARNO Studio Operation ${state.opId}, diagnose trial ${trial.n}: read its debrief and diagnostics, say what most likely went wrong, and propose a change that fixes it.`;
  drawAgentLine();
  const request = !old && h('div', { class: 'notice' },
    h('p', {}, h('b', {}, `Ask your connected agent to diagnose trial ${trial.n}.`), ' What it proposes appears under Proposals and changes nothing until you apply it.'),
    agentLine, button('Copy the request', () => copy(ask, 'Copied. Paste it to your agent.'), '', { 'data-key': 'copy-diagnose' }));
  const act = !old && button(done ? 'Collect again' : 'Collect diagnostics', collect, '', { 'data-key': 'diagnose' });
  if (!done) {
    return { act, body: [h('p', {}, 'Looks for a crash WARNO left, checks the installed files and the mods that are on, and finds the knowledge records that match your report. No AI runs here.'), request] };
  }
  const wrong = done.findings.filter(f => f.ok === false).length;
  return { act, body: [
    h('p', { class: wrong ? 'bad' : 'ok' }, `${wrong ? `${many(wrong, 'finding')} to look at` : 'Nothing wrong was found'}. Collected ${when(done.at)}.`), request,
    h('h3', {}, 'Findings'), verdicts(done.findings, 'findings', 'in order'),
    done.records.length > 0 && [h('h3', {}, 'Knowledge records that match'), h('table', {}, done.records.map(r => h('tr', {},
      h('td', {}, plain(r.summary), h('div', { class: 'dim' }, r.id)), h('td', { class: 'dim kind' }, [r.kind, r.status].filter(Boolean).join(', ')))))]] };
}

const PANELS = { build: buildPanel, install: installPanel, play: playPanel, debrief: debriefPanel, diagnose: diagnosePanel };

// ---- the page

function standing(trial, name, next, running) {
  if (running?.step === name) return ['Running…', 'caution'];
  const now = status(trial, name === 'play' ? 'debrief' : name);   // the report says that it was played
  if (now === 'failed') return ['Failed', 'bad'];
  if (next === name) return ['Next', 'next'];
  if (now === 'ok') return name === 'debrief' ? OUTCOMES[trial.steps.debrief.outcome] : ['Done', 'ok'];
  return [trial && name === 'install' && status(trial, 'debrief') === 'ok' ? 'Skipped' : 'To do', 'dim'];
}

// The seconds a step has run, counted without a redraw.
const elapsed = h('span', { class: 'at' });
let since = null;
function tick() { if (since) elapsed.textContent = clock(Math.max(0, (Date.now() - Date.parse(since)) / 1000)); }
setInterval(tick, 1000);

// One main button: the step's own when it is the next thing to do, else the way on.
function actions(name, act, next) {
  const main = el => { el.classList.add('go'); return el; };
  const on = (step, text) => main(button(text, () => update({ step, trouble: null }), '', { 'data-key': 'next-step' }));
  if (name === next && act) return [main(act)];
  if (next === 'play' && name === 'play') return [on('debrief', 'I have played it: report')];
  if (next === 'play' && name === 'debrief') return [main(act)];
  if (next === 'again') return [main(button('Start next trial', build, '', { 'data-key': 'next-trial' })), name !== 'build' && act];
  return [on(next, `Next: ${NAMES[next].toLowerCase()}`), act];
}

function trialRow(t) {
  const { loop, viewing } = state;
  const shown = t.n === (viewing ?? loop.trial.n);
  const [text, cls] = t.outcome ? OUTCOMES[t.outcome] : t.steps.build === 'failed' ? ['Build failed', 'bad']
    : [t.steps.install === 'ok' ? 'Installed, not reported' : 'Built, not installed', 'dim'];
  return h('tr', { class: shown && 'on' }, h('td', { class: 'num' }, String(t.n)), h('td', {}, when(t.started)), h('td', {}, t.game_build ?? 'unknown'),
    h('td', { class: cls }, text), h('td', {}, shown ? 'Shown' : button(t.n === loop.trial.n ? 'Back to it' : 'Look', () => view(t.n), '', { 'data-key': `trial-${t.n}` })));
}

export function drawBuild(el) {
  const { loop, stepping, trouble } = state;
  if (!loop) {
    refresh(el, h('h2', {}, 'Trials'), h('p', { class: loop === null ? 'bad' : 'dim' }, loop === null
      ? 'This studio was started before it could run trials. Stop it in its terminal (Ctrl+C), start it again, and reload this page.' : 'Reading the trials…'));
    return;
  }
  const old = viewed();
  const trial = old ?? loop.trial;
  const running = stepping ?? loop.running;
  const next = old ? null : nextStep(loop);
  const open = name => name === 'build' || status(trial, 'build') === 'ok';
  const wanted = state.step ?? (old ? 'build' : next === 'again' ? (trial.steps.diagnose ? 'diagnose' : 'debrief') : next);
  const shown = open(wanted) ? wanted : 'build';
  const { body, act } = PANELS[shown](trial, { old: Boolean(old), changed: !old && loop.changed, installedAt: old ? null : loop.installed_at });
  const acts = old ? [] : actions(shown, act, next).filter(Boolean);
  for (const b of acts) if (running && b.dataset.key !== 'next-step') b.disabled = true;
  since = running?.since ?? null;
  tick();
  refresh(el, h('h2', {}, trial ? `Trial ${trial.n}` : 'The first trial', old && ', read only'),
    old ? h('p', {}, button(`Back to trial ${loop.trial.n}`, () => view(loop.trial.n), '', { 'data-key': 'back' }))
      : h('p', { class: 'dim intro' }, 'Build, install, play, report, find the cause, change the Operation, and go round again. You start the game; the studio never does.'),
    h('ol', { class: 'steps' }, STEPS.map(name => {
      const [text, cls] = standing(trial, name, next, old ? null : running);
      return h('li', {}, button([h('b', {}, NAMES[name]), h('small', { class: cls }, text)], () => update({ step: name, trouble: null }), name === shown ? 'shown' : '',
        { disabled: !open(name), 'data-key': `step-${name}`, 'aria-current': name === shown && 'step' }));
    })),
    h('section', { class: 'panel', 'aria-label': NAMES[shown] },
      running && h('p', { class: 'busy', role: 'status' }, h('progress', {}), `${DOING[running.step]}… `, elapsed),
      trouble && h('p', { class: 'bad', role: 'alert' }, trouble),
      acts.length > 0 && h('div', { class: 'btns acts' }, acts),
      next === 'again' && !loop.changed && trial.steps.debrief.outcome !== 'clean'
        && h('p', { class: 'caution' }, 'The Operation has not changed since this trial. Change it, or apply a proposal, before the next one.'), body),
    loop.trials.length > 0 && h('section', { class: 'trials' }, h('h3', {}, 'All trials'),
      h('table', {}, h('tr', {}, ['Trial', 'Built', 'Game version', 'Outcome', ''].map(t => h('th', {}, t))), loop.trials.map(trialRow)),
      !old && used(trial) && next !== 'again' && shown !== 'build' && h('div', { class: 'btns' },
        button('Start next trial', build, '', { disabled: Boolean(running), 'data-key': 'next-trial' }))));
}
