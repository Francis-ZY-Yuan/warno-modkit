// The Build tab: one trial after another. Build the mod, install it, play it, say what happened, find out why. The
// modder starts the game and plays; the studio never does.
import { h, button, refresh } from './dom.js';
import { state, select, update } from './store.js';
import { clock, locate } from './doc.js';
import { copy } from './agent.js';
import { readable } from './units.js';
import { STEPS, build, bounds, toAgree, collect, draft, draftRecord, install, keepRecord, nextStep, recordOf, saveReport, status, used, view, viewed, write } from './pipeline.js';
import { has, moment, pieces, t, told } from './i18n.js';

// In words: trial.<step> and trial.<step>.doing, outcome.<outcome>, sheet.<group>, seen.<answer>, asked.<question>, verdict.<ok>.
const OUTCOMES = { menu: 'bad', load: 'bad', stopped: 'bad', trouble: 'caution', clean: 'ok', unclear: 'dim' };
const outcome = name => [t(`outcome.${name}`), OUTCOMES[name]];
const SEEN = () => ['seen', 'not_seen', 'wrong'].map(x => [x, t(`seen.${x}`)]);
const QUESTIONS = () => ['reached_menu', 'loaded', 'played_to_end'].map(x => [x, t(`asked.${x}`)]);
const VERDICTS = { true: 'ok', false: 'bad', null: 'dim' };

const when = time => moment(time, { dateStyle: 'medium', timeStyle: 'short' });
const plain = text => text.replace(/\s*\[\[[a-z0-9-]+\]\]/g, '');   // a record's ID is for the agent, not for the player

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
  return there && button(there.sel?.id ?? there.sel?.token ?? t('build.show'), () => select(there.sel, there.tab ?? 'map'), '',
    { title: t('build.goTo', { where }), 'data-key': key });
}

const verdictRows = (rows, key) => rows.length > 0 && h('table', { class: 'verdicts' }, rows.map((r, i) => {
  return h('tr', {}, h('td', { class: VERDICTS[r.ok] }, t(`verdict.${r.ok}`)), h('td', {}, r.gate && h('span', { class: 'dim' }, `${r.gate}: `), told(plain(r.message)),
    r.records?.length > 0 && h('div', { class: 'dim' }, t('build.records', { ids: r.records.join(', ') }))), h('td', {}, placeLink(r.where, `${key}-${i}`)));
}));

// Failures in sight; the rest behind a fold.
function verdicts(rows, key, good) {
  const of = ok => rows.filter(r => r.ok === ok);
  const [passed, notes] = [of(true), of(null)];
  const title = [passed.length > 0 && t(`verdicts.${good}`, { n: passed.length }), notes.length > 0 && t('verdicts.notes', { n: notes.length })].filter(Boolean).join(t('comma'));
  return [verdictRows(of(false), key), title && fold(key, title, verdictRows([...passed, ...notes], `${key}-rest`))];
}

// ---- the panels, one for each step: {body, act}. `act` is the step's own button, when it can be pressed at all.

function buildPanel(trial, { changed, old }) {
  const done = trial?.steps.build;
  const act = !old && button(!done ? t('build.make') : used(trial) ? t('build.next') : t('build.again'), build, '', { 'data-key': 'build' });
  const code = !old && toAgree();
  const asks = code && h('div', { class: 'notice' }, h('p', {}, h('b', {}, t('build.code')), ' ', t('build.code.new')),
    bounds(code).map(line => h('p', {}, line)),
    fold('code-files', t('count.files', { n: code.files.length }), h('ul', {}, code.files.map(f => h('li', {}, f)))));
  if (!done) return { act, body: [asks, h('p', {}, t('build.says'))] };
  const failed = done.log.filter(r => r.ok === false).length;
  return { act, body: [asks,
    h('p', { class: done.status === 'ok' ? 'ok' : 'bad' }, done.status === 'ok'
      ? t('build.done', { build: String(trial.game_build ?? t('version.unknown')), files: t('count.files', { n: done.files.length }) })
      : t('build.failed', { n: failed })),
    done.status === 'ok' && !trial.verified && h('p', { class: 'caution' }, t('build.unverified')),
    changed && h('p', { class: 'caution' }, t('build.changed')),
    verdicts(done.log, 'gates', 'passed'),
    done.files.length > 0 && fold('built-files', t('build.files'), h('ul', {}, done.files.map(f => h('li', {}, f))))] };
}

function installPanel(trial, { changed, old, installedAt }) {
  const done = trial.steps.install;
  const act = !old && !changed && button(done ? t('install.again') : t('install.n', { n: trial.n }), install, '', { 'data-key': 'install' });
  const before = [h('p', {}, pieces('install.says', { folder: h('b', {}, trial.sheet.mod_folder) })),
    changed && h('p', { class: 'caution' }, t('install.changed'))];
  if (!done) return { act, body: old ? h('p', { class: 'dim' }, t('install.not')) : before };
  if (done.status !== 'ok') {
    return { act, body: [h('p', { class: 'bad' }, done.gates.some(r => r.ok === false) ? t('install.beside') : t('install.failed')),
      verdicts(done.gates, 'beside', 'passed'), h('pre', {}, done.log.join('\n')), !old && before] };
  }
  const bytes = done.files.reduce((sum, f) => sum + f.size, 0);
  return { act, body: [
    h('p', { class: 'ok' }, [t('install.done', { when: when(done.at) }), done.replaced && t('install.replaced')].filter(Boolean).join(' ')),
    h('dl', { class: 'facts' },
      h('dt', {}, t('install.to')), h('dd', {}, h('code', {}, installedAt ?? done.folder),
        fold('installed-files', `${t('count.files', { n: done.files.length })}${t('comma')}${size(bytes)}`,
          h('table', {}, done.files.map(f => h('tr', {}, h('td', {}, f.path), h('td', { class: 'num' }, size(f.size))))))),
      done.other_files.length > 0 && [h('dt', {}, t('install.also')), h('dd', {}, t(done.other_files.length > 1 ? 'install.lists' : 'install.list', { files: done.other_files.join(', ') }))],
      h('dt', {}, t('install.on')), h('dd', {}, done.active.join(', ') || t('none.short')),
      installedAt && [h('dt', {}, t('install.remove')), h('dd', {}, t('install.remove.how'), ' ',
        button(t('install.copy'), () => copy(installedAt, t('copied.path')), '', { 'data-key': 'copy-folder' }))]),
    verdicts(done.gates, 'beside', 'beside')] };
}

const grouped = (lines, draw) => lines.map((line, i) => [line.group !== lines[i - 1]?.group && h('h5', {}, has(`sheet.${line.group}`) ? t(`sheet.${line.group}`) : line.group), draw(line, i + 1)]);

function sheetLine(trial, line, n, old) {
  const noted = old ? null : draft(trial).lines.find(l => l.id === line.id);
  const tick = noted && h('input', { type: 'checkbox', checked: noted.seen === 'seen', 'data-key': `tick-${line.id}`,
    onchange: e => { write(trial, noted, 'seen', e.target.checked ? 'seen' : 'not_watched'); update(); } });
  return h('div', { class: 'look' }, h('label', {}, tick ?? `${n}.`, h('b', {}, told(line.title), at(line))), h('p', {}, readable(told(plain(line.watch)), line.units)),
    h('ul', { class: 'dim' }, line.readings.map(r => h('li', {}, told(plain(r))))));
}

function playPanel(trial, { old }) {
  const { sheet } = trial;
  return { body: [
    !old && h('p', {}, status(trial, 'install') === 'ok'
      ? t('play.ready')
      : t('play.installFirst')),
    h('article', { class: 'paper playsheet' },
      h('div', { class: 'top' }, h('h3', {}, t('play.title', { title: sheet.title, n: trial.n })), button(t('print'), () => print(), '', { 'data-key': 'print' })),
      h('p', { class: 'dim' }, t('play.built', { build: String(trial.game_build ?? t('version.unknown')), clock: told(sheet.clock) })),
      h('ol', {}, h('li', {}, pieces('play.start', { folder: h('b', {}, sheet.mod_folder) })),
        h('li', {}, t('play.relaunch')),
        h('li', {}, t('play.open', { title: sheet.title })),
        h('li', {}, t('play.error'))),
      grouped(sheet.lines, (line, n) => sheetLine(trial, line, n, old)))] };
}

// Buttons of which one or none is on: pressing the one that is on takes the answer back.
const answer = (key, name, options, value, blank, set) => h('span', { class: 'choose', role: 'group', 'aria-label': name }, options.map(([id, text]) =>
  button(text, () => { set(value === id ? blank : id); update(); }, value === id ? 'on' : '', { 'data-key': `${key}-${id}`, 'aria-pressed': String(value === id) })));

// Saved at every key, so a redraw or a reload loses nothing.
const words = (tag, trial, part, key, dataKey, props) => h(tag, { ...props, value: part[key], maxlength: 4000, 'data-key': dataKey,
  oninput: e => write(trial, part, key, e.target.value) });

function reportRead(trial, saved) {
  const titles = new Map(trial.sheet.lines.map(l => [l.id, told(l.title)]));
  const colour = { yes: 'ok', seen: 'ok', no: 'bad', wrong: 'bad', not_seen: 'bad' };
  const line = (text, value, note) => h('tr', {}, h('td', {}, text), h('td', { class: colour[value] ?? 'dim' }, t(`seen.${value}`)), h('td', {}, note));
  return [h('table', {}, QUESTIONS().map(([key, text]) => line(text, saved[key], '')), saved.lines.map(l => line(titles.get(l.id) ?? l.id, l.seen, l.note))),
    saved.error_text && [h('h5', {}, t('report.error')), h('pre', {}, saved.error_text)],
    saved.text && [h('h5', {}, t('report.else')), h('p', { class: 'asis' }, saved.text)]];
}

// What the play showed, as a knowledge record (warno-record-finding): the server drafts it, the modder mends and keeps it.
function recordPart(trial) {
  const record = recordOf(trial);
  const head = h('h3', {}, t('record.title'));
  if (!record?.text) {
    return h('div', { class: 'record' }, head, h('p', { class: 'dim' }, t('record.says')),
      record?.trouble && h('p', { class: 'bad' }, record.trouble), button(t('record.draft'), () => draftRecord(trial), '', { 'data-key': 'record-draft' }));
  }
  if (record.path) return h('div', { class: 'record' }, head, h('p', { class: 'ok' }, t('record.saved', { path: record.path })));
  return h('div', { class: 'record' }, head, h('p', { class: 'dim' }, t('record.edit', { folder: record.folder })),
    h('textarea', { class: 'record-text', value: record.text, rows: 16, maxlength: 20000, spellcheck: 'false', 'aria-label': t('record.title'),
      'data-key': 'record-text', oninput: e => { record.text = e.target.value; } }),
    record.trouble && h('p', { class: 'bad' }, record.trouble), button(t('record.save'), () => keepRecord(trial), '', { 'data-key': 'record-save' }));
}

function debriefPanel(trial, { old }) {
  const saved = trial.steps.debrief;
  if (old && !saved) return { body: h('p', { class: 'dim' }, t('report.none')) };
  const result = saved && h('p', { class: OUTCOMES[saved.outcome] }, t('report.made', { outcome: t(`outcome.${saved.outcome}`), when: when(saved.at) }));
  if (old) return { body: [result, reportRead(trial, saved), recordPart(trial)] };
  const report = draft(trial);
  const noted = new Map(report.lines.map(l => [l.id, l]));
  return {
    act: button(saved ? t('report.saveNew') : t('report.save'), saveReport, '', { 'data-key': 'debrief' }),
    body: [result,
      h('p', { class: 'dim' }, [t('report.blank'), saved && t('report.clears')].filter(Boolean).join(' ')),
      h('div', { class: 'asked' }, QUESTIONS().map(([key, text]) => h('div', {}, h('span', {}, text),
        answer(key, text, [['yes', t('seen.yes')], ['no', t('seen.no')]], report[key], 'unknown', v => write(trial, report, key, v))))),
      h('div', { class: 'asked' }, grouped(trial.sheet.lines, line => {
        const part = noted.get(line.id);
        return h('div', {}, h('span', {}, told(line.title), at(line), h('small', { class: 'dim' }, readable(told(plain(line.watch)), line.units))),
          answer(`seen-${line.id}`, told(line.title), SEEN(), part.seen, 'not_watched', v => write(trial, part, 'seen', v)),
          words('input', trial, part, 'note', `note-${line.id}`, { placeholder: t('report.note'), 'aria-label': t('edit.value', { what: t('report.note'), value: told(line.title) }) }));
      })),
      h('label', { class: 'free' }, t('report.errorText'), words('textarea', trial, report, 'error_text', 'error-text')),
      h('label', { class: 'free' }, t('report.noticed'), words('textarea', trial, report, 'text', 'report-text')),
      saved && recordPart(trial)] };
}

// Filled by itself, here and on the Implementation page: news of the agent must not redraw a report being written.
export const agentLine = h('p', { class: 'dim' });
export function drawAgentLine() {
  const { agent } = state;
  const ago = Math.round((Date.now() - Date.parse(agent?.seen ?? '')) / 60e3);
  const text = !agent ? t('agent.seen.unknown')
    : Number.isNaN(ago) ? t('agent.seen.never')
      : t(ago < 1 ? 'agent.seen.now' : ago < 60 ? 'agent.seen.minutes' : 'agent.seen.hours', { name: agent.name || t('agent.some'), n: ago < 60 ? ago : Math.round(ago / 60) });
  if (agentLine.textContent !== text) agentLine.textContent = text;
}

function diagnosePanel(trial, { old }) {
  const done = trial.steps.diagnose;
  if (old && !done) return { body: h('p', { class: 'dim' }, t('diagnose.none')) };
  const ask = t('diagnose.ask', { op: state.opId, n: trial.n });
  drawAgentLine();
  const request = !old && h('div', { class: 'notice' },
    h('p', {}, h('b', {}, t('diagnose.agent', { n: trial.n })), ' ', t('diagnose.agent.then')),
    agentLine, button(t('copyRequest'), () => copy(ask, t('copied.agent')), '', { 'data-key': 'copy-diagnose' }));
  const act = !old && button(done ? t('diagnose.again') : t('diagnose.collect'), collect, '', { 'data-key': 'diagnose' });
  if (!done) {
    return { act, body: [h('p', {}, t('diagnose.says')), request] };
  }
  const wrong = done.findings.filter(f => f.ok === false).length;
  return { act, body: [
    h('p', { class: wrong ? 'bad' : 'ok' }, t(wrong ? 'diagnose.found' : 'diagnose.clean', { n: wrong, when: when(done.at) })), request,
    h('h3', {}, t('diagnose.findings')), verdicts(done.findings, 'findings', 'order'),
    done.records.length > 0 && [h('h3', {}, t('diagnose.records')), h('table', {}, done.records.map(r => h('tr', {},
      h('td', {}, plain(r.summary), h('div', { class: 'dim' }, r.id)), h('td', { class: 'dim kind' }, [r.kind, r.status].filter(Boolean).join(', ')))))]] };
}

const PANELS = { build: buildPanel, install: installPanel, play: playPanel, debrief: debriefPanel, diagnose: diagnosePanel };

// ---- the page

function standing(trial, name, next, running) {
  if (running?.step === name) return [t('trial.running'), 'caution'];
  const now = status(trial, name === 'play' ? 'debrief' : name);   // the report says that it was played
  if (now === 'failed') return [t('trial.failed'), 'bad'];
  if (next === name) return [t('trial.next'), 'next'];
  if (now === 'ok') return name === 'debrief' ? outcome(trial.steps.debrief.outcome) : [t('trial.done'), 'ok'];
  return [trial && name === 'install' && status(trial, 'debrief') === 'ok' ? t('trial.skipped') : t('trial.todo'), 'dim'];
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
  if (next === 'play' && name === 'play') return [on('debrief', t('trial.played'))];
  if (next === 'play' && name === 'debrief') return [main(act)];
  if (next === 'again') return [main(button(t('build.next'), build, '', { 'data-key': 'next-trial' })), name !== 'build' && act];
  return [on(next, t('trial.goOn', { step: t(`trial.${next}`) })), act];
}

function trialRow(one) {
  const { loop, viewing } = state;
  const shown = one.n === (viewing ?? loop.trial.n);
  const [text, cls] = one.outcome ? outcome(one.outcome) : one.steps.build === 'failed' ? [t('trial.buildFailed'), 'bad']
    : [one.steps.install === 'ok' ? t('trial.installed') : t('trial.built'), 'dim'];
  return h('tr', { class: shown && 'on' }, h('td', { class: 'num' }, String(one.n)), h('td', {}, when(one.started)), h('td', {}, one.game_build ?? t('version.unknown')),
    h('td', { class: cls }, text), h('td', {}, shown ? t('trial.shown') : button(one.n === loop.trial.n ? t('trial.back') : t('trial.look'), () => view(one.n), '', { 'data-key': `trial-${one.n}` })));
}

export function drawBuild(el) {
  const { loop, stepping, trouble } = state;
  if (!loop) {
    refresh(el, h('h2', {}, t('trials')), h('p', { class: loop === null ? 'bad' : 'dim' }, loop === null
      ? t('trials.old') : t('trials.reading')));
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
  refresh(el, h('h2', {}, !trial ? t('trial.first') : old ? t('trial.old', { n: trial.n }) : t('trial.n', { n: trial.n })),
    old ? h('p', {}, button(t('trial.backTo', { n: loop.trial.n }), () => view(loop.trial.n), '', { 'data-key': 'back' }))
      : h('p', { class: 'dim intro' }, t('trials.intro')),
    h('ol', { class: 'steps' }, STEPS.map(name => {
      const [text, cls] = standing(trial, name, next, old ? null : running);
      return h('li', {}, button([h('b', {}, t(`trial.${name}`)), h('small', { class: cls }, text)], () => update({ step: name, trouble: null }), name === shown ? 'shown' : '',
        { disabled: !open(name), 'data-key': `step-${name}`, 'aria-current': name === shown && 'step' }));
    })),
    h('section', { class: 'panel', 'aria-label': t(`trial.${shown}`) },
      running && h('p', { class: 'busy', role: 'status' }, h('progress', {}), `${t(`trial.${running.step}.doing`)}… `, elapsed),
      trouble && h('p', { class: 'bad', role: 'alert' }, trouble),
      acts.length > 0 && h('div', { class: 'btns acts' }, acts),
      next === 'again' && !loop.changed && trial.steps.debrief.outcome !== 'clean'
        && h('p', { class: 'caution' }, t('trial.unchanged')), body),
    loop.trials.length > 0 && h('section', { class: 'trials' }, h('h3', {}, t('trials.all')),
      h('table', {}, h('tr', {}, [t('trials.trial'), t('trials.built'), t('trials.game'), t('trials.outcome'), ''].map(t => h('th', {}, t))), loop.trials.map(trialRow)),
      !old && used(trial) && next !== 'again' && shown !== 'build' && h('div', { class: 'btns' },
        button(t('build.next'), build, '', { disabled: Boolean(running), 'data-key': 'next-trial' }))));
}
