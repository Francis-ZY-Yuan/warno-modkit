// Build: make the mod folder. The modder plays it; the studio never starts the game.
import * as api from './api.js';
import { h, button, refresh } from './dom.js';
import { state, update, fail } from './store.js';

async function build() {
  const { opId } = state;
  let buildResult = null;
  update({ building: true, buildResult });
  try { buildResult = await api.build(opId); } catch (error) { fail(error); }
  if (state.opId === opId) update({ building: false, buildResult });
}

export function drawBuild(el) {
  const { building, buildResult: r } = state;
  refresh(el, h('h3', {}, 'Build'),
    h('p', { class: 'dim' }, 'Makes the mod from the Operation as it is now. You start the game yourself.'),
    button(building ? 'Building…' : 'Build the mod', build, 'go', { disabled: building, 'data-key': 'build' }),
    r && [h('p', { class: r.ok ? 'ok' : 'bad' }, r.ok ? `Built in ${r.out_dir}` : 'The build failed.'), h('pre', {}, r.log.join('\n'))]);
}
