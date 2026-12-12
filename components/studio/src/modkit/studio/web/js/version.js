// Three game builds side by side: the one installed here, the one this kit was played clean on, and the one the open
// Operation was last built on. They should agree; a press says what it means when they do not.
import { h, refresh } from './dom.js';
import { state } from './store.js';

let about = null;

// What the server knows. One from before these fields says only which build is installed and whether it is verified.
function facts() {
  const { status, doc } = state;
  const install = status.install ?? { found: Boolean(status.configured || status.game_build), build: status.game_build };
  const game = install.found && install.build ? String(install.build) : null;
  const builds = (status.verified_builds ?? (status.verified && game ? [game] : [])).map(String).sort((a, b) => a - b);
  return { found: install.found, game, builds, latest: builds.at(-1) ?? null,
    verified: builds.length ? builds.includes(game) : Boolean(status.verified),
    op: doc ? { build: doc.game_build ? String(doc.game_build) : null } : null };
}

function gamePart({ found, game }) {
  const name = 'Game';
  if (!found) {
    return { name, value: 'not found', level: 'bad', says: 'No WARNO installation was found, so the checks and the build cannot run. '
      + 'Point the kit at your install with the warno-setup skill, then start the studio again.' };
  }
  if (!game) return { name, value: 'unknown', level: 'caution', says: 'WARNO is installed here, but its build number could not be read.' };
  return { name, value: game, says: 'The build of WARNO installed on this computer.' };
}

function kitPart({ found, game, builds, latest, verified }) {
  const part = { name: 'Kit verified', value: latest ?? (game ? 'another build' : 'unknown') };
  const tested = `${latest ? 'The newest game build this kit has been tested on in play.' : 'This kit was tested in play on other game builds.'}${
    builds.length > 1 ? ` It was also tested on ${builds.slice(0, -1).join(' and ')}.` : ''}`;
  if (!found || !game) return { ...part, says: tested };
  if (verified) return { ...part, says: `${tested} Your game is covered.` };
  const newer = !latest || Number(game) > Number(latest);
  return { ...part, level: 'caution', says: `${tested} ${newer
    ? 'Your game is newer. You can still edit, check and build, but a passing check is provisional until you have played the mod.'
    : 'Your game is not one of them. Update it in Steam, or treat a passing check as provisional.'}` };
}

function opPart({ game, op }) {
  const part = { name: 'Op built on', value: op.build ?? 'not built' };
  if (!op.build) return { ...part, says: 'No successful build is recorded for this Operation. Build it from the Build tab once its checks pass.' };
  if (!game) return { ...part, says: 'The game build this Operation was last built for.' };
  if (op.build === game) return { ...part, says: 'This Operation was built for the game you have installed.' };
  return { ...part, level: 'caution', says: `This Operation was built for ${op.build}, but your game is ${game}. Build it again before you play it.` };
}

function place() {
  const anchor = document.getElementById('version')?.getBoundingClientRect();
  if (!anchor) return;
  about.style.left = `${Math.max(8, Math.min(anchor.right - about.offsetWidth, innerWidth - about.offsetWidth - 8))}px`;
  about.style.top = `${anchor.bottom + 6}px`;
}

export function versionControl() {
  if (!state.status) return null;
  const known = facts();
  const parts = [gamePart(known), kitPart(known), known.op && opPart(known)].filter(Boolean);
  if (!about) {
    about = h('div', { id: 'version-about', popover: 'auto', ontoggle: e => { if (e.newState === 'open') place(); } });
    document.body.append(about);
    addEventListener('resize', () => about.hidePopover());
  }
  refresh(about, h('dl', {}, parts.map(p => h('div', {}, h('dt', {}, p.name, h('span', { class: p.level }, p.value)), h('dd', {}, p.says)))));
  return h('button', { type: 'button', id: 'version', popovertarget: 'version-about', 'data-key': 'version', title: 'What these game builds mean',
    'aria-label': `Game builds. ${parts.map(p => `${p.name}: ${p.value}`).join('. ')}` },
  parts.map(p => h('span', { class: p.level }, p.name, h('strong', {}, p.value))));
}
