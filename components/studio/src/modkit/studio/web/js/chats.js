// The conversation about each Operation, kept in this browser across a reload. The Operation itself is on the server.
const KEEP = 100;   // messages
const key = opId => `studio.chat.${opId}`;

export function savedChat(opId) {
  try {
    const chat = JSON.parse(localStorage.getItem(key(opId))) ?? [];
    // One left in the middle of "Applying…" may or may not have been applied: the server knows, and answers Apply.
    return chat.map(m => (m.outcome === 'Applying…' ? { ...m, outcome: null } : m));
  } catch { return []; }
}

export function saveChat(opId, chat) {
  try {
    if (chat.length) localStorage.setItem(key(opId), JSON.stringify(chat.slice(-KEEP)));
    else forgetChat(opId);
  } catch (error) { console.warn('The conversation could not be kept:', error); }   // storage full or blocked
}

export const forgetChat = opId => localStorage.removeItem(key(opId));
