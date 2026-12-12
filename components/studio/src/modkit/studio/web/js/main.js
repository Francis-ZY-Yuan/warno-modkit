// Start-up, opening an Operation, and the redraw of every view.
import * as api from './api.js';
import { $ } from './dom.js';
import { state, update, fresh, onDraw, fail, runChecks, settled } from './store.js';
import { applyLayout, setUpGrip } from './layout.js';
import { drawBar } from './bar.js';
import { drawStart } from './start.js';
import { drawLeft } from './left.js';
import { drawMap, fitMap } from './map.js';
import { drawInspector } from './inspector.js';
import { drawForces } from './forces.js';
import { drawTexts } from './texts.js';
import { drawFlow } from './flow.js';
import { drawChecks } from './checks.js';
import { drawProposals } from './proposals.js';
import { keepLooking, loadCommand, look } from './agent.js';
import { drawHistory } from './history.js';
import { drawAgentLine, drawBuild } from './build.js';
import { loadLoop, watchLoop } from './pipeline.js';
import { drawComments, drawTalk } from './comments.js';

const PAGES = { map: drawMap, forces: drawForces, texts: drawTexts, history: drawHistory, build: drawBuild };

function draw() {
  const open = Boolean(state.doc);
  $('start').hidden = open;
  $('editor').hidden = !open;
  document.title = open ? `${state.doc.identity.name} · WARNO Studio` : 'WARNO Studio';
  applyLayout();
  drawBar($('bar'));
  if (!open) { drawStart($('start')); return; }
  for (const [name, page] of Object.entries(PAGES)) {
    $(name).hidden = state.tab !== name;
    if (state.tab === name) page($(name));
  }
  drawLeft($('left'));
  drawInspector($('inspector'));
  drawFlow($('flow'));
  drawChecks($('checks'));
  drawProposals($('proposals'));
  drawTalk($('talk'));
}

function drawNews() {
  drawBar($('bar'));
  if (state.doc) { drawProposals($('proposals')); drawTalk($('talk')); drawAgentLine(); }
  drawComments();
}

onDraw(() => { draw(); drawComments(); }, drawNews);

// The address names the open Operation, so a reload or the back button lands where it should.
async function route() {
  const id = decodeURIComponent(location.hash.slice(1));
  if (id === (state.opId ?? '')) return;
  update({ ...fresh(), opId: id || null });
  if (!id) { update({ ops: await api.ops() }); return; }
  try {
    await settled();   // edits still on their way, perhaps to this Operation
    const { doc, head } = await api.getOp(id);
    if (state.opId !== id) return;
    fitMap();
    update({ doc, head });
    look();
    loadLoop();
    runChecks();
  } catch (error) {
    fail(error);
    if (state.opId === id && !state.doc) location.hash = '';
  }
}

const load = async (key, request) => {
  try { update({ [key]: await request() }); } catch (error) { fail(error); }
};

addEventListener('hashchange', () => route().catch(fail));
addEventListener('resize', () => update());
setUpGrip($('grip'));
await Promise.all([load('status', api.status), load('maps', api.maps), load('ops', api.ops), loadCommand()]);
route().catch(fail);
keepLooking();
watchLoop();
