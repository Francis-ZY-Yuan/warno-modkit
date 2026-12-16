// Three game builds side by side: the one installed here, the one this kit was played clean on, and the one the open
// Operation was last built on. They should agree; a press says what it means when they do not.
import { h } from './dom.js';
import { state } from './store.js';
import { slip } from './popover.js';
import { listed, t } from './i18n.js';

// What the server knows. One from before these fields says only which build is installed and whether it is verified.
function facts() {
  const { status, doc, loop } = state;
  const install = status.install ?? { found: Boolean(status.configured || status.game_build), build: status.game_build };
  const game = install.found && install.build ? String(install.build) : null;
  const builds = (status.verified_builds ?? (status.verified && game ? [game] : [])).map(String).sort((a, b) => a - b);
  // The newest good build is a trial's; the document names the last one from before there were trials.
  const built = loop?.trials.find(t => t.steps.build === 'ok')?.game_build ?? doc?.game_build;
  return { found: install.found, game, builds, latest: builds.at(-1) ?? null,
    verified: builds.length ? builds.includes(game) : Boolean(status.verified),
    op: doc ? { build: built ? String(built) : null } : null };
}

function gamePart({ found, game }) {
  const name = t('version.game');
  if (!found) {
    return { name, value: t('version.notFound'), level: 'bad', says: t('version.game.none') };
  }
  if (!game) return { name, value: t('version.unknown'), level: 'caution', says: t('version.game.unread') };
  return { name, value: game, says: t('version.game.says') };
}

function kitPart({ found, game, builds, latest, verified }) {
  const part = { name: t('version.kit'), value: latest ?? (game ? t('version.kit.other') : t('version.unknown')) };
  const tested = [latest ? t('version.kit.newest') : t('version.kit.others'),
    builds.length > 1 && t('version.kit.also', { builds: listed(builds.slice(0, -1)) })].filter(Boolean).join(' ');
  if (!found || !game) return { ...part, says: tested };
  if (verified) return { ...part, says: `${tested} ${t('version.kit.covered')}` };
  const newer = !latest || Number(game) > Number(latest);
  return { ...part, level: 'caution', says: `${tested} ${newer
    ? t('version.kit.newer')
    : t('version.kit.older')}` };
}

function opPart({ game, op }) {
  const part = { name: t('version.op'), value: op.build ?? t('version.op.none') };
  if (!op.build) return { ...part, says: t('version.op.unbuilt') };
  if (!game) return { ...part, says: t('version.op.last') };
  if (op.build === game) return { ...part, says: t('version.op.same') };
  return { ...part, level: 'caution', says: t('version.op.differs', { op: op.build, game }) };
}

export function versionControl() {
  if (!state.status) return null;
  const known = facts();
  const parts = [gamePart(known), kitPart(known), known.op && opPart(known)].filter(Boolean);
  slip('version-about', 'version', h('dl', {}, parts.map(p => h('div', {}, h('dt', {}, p.name, h('span', { class: p.level }, p.value)), h('dd', {}, p.says)))));
  return h('button', { type: 'button', id: 'version', popovertarget: 'version-about', 'data-key': 'version', title: t('version.help'),
    'aria-label': [t('version.builds'), ...parts.map(p => `${p.name}: ${p.value}`)].join('. ') },
  parts.map(p => h('span', { class: p.level }, p.name, h('strong', {}, p.value))));
}
