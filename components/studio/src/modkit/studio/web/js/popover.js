// A slip of paper that opens under a control of the top bar. The control carries popovertarget=<id>, and the slip
// stays in the page when the bar is redrawn.
import { h, refresh } from './dom.js';

const made = new Map();

function place(el, anchorId) {
  const anchor = document.getElementById(anchorId)?.getBoundingClientRect();
  if (!anchor) return;
  el.style.left = `${Math.max(8, Math.min(anchor.right - el.offsetWidth, innerWidth - el.offsetWidth - 8))}px`;
  el.style.top = `${anchor.bottom + 6}px`;
}

export function slip(id, anchorId, ...content) {
  let el = made.get(id);
  if (!el) {
    el = h('div', { id, class: 'paper slip', popover: 'auto', 'data-comment-free': true,
      ontoggle: e => { if (e.newState === 'open') place(el, anchorId); } });
    made.set(id, el);
    document.body.append(el);
    addEventListener('resize', () => el.hidePopover());
  }
  refresh(el, ...content);
}
