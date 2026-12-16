// JSON pointers, and JSON Patch (add, remove, replace) applied to a copy: the preview of a proposal.
export const pointer = (...keys) => keys.map(k => '/' + String(k).replaceAll('~', '~0').replaceAll('/', '~1')).join('');
export const keysOf = ptr => ptr.split('/').slice(1).map(k => k.replaceAll('~1', '/').replaceAll('~0', '~'));

export function applied(doc, patch) {
  let out = structuredClone(doc);
  for (const { op, path, value } of patch) {
    const keys = keysOf(path);
    const last = keys.pop();
    if (last === undefined) { out = structuredClone(value); continue; }
    const at = keys.reduce((node, key) => node[key], out);
    if (Array.isArray(at)) {
      const i = last === '-' ? at.length : Number(last);
      if (op === 'add') at.splice(i, 0, structuredClone(value));
      else if (op === 'remove') at.splice(i, 1);
      else at[i] = structuredClone(value);
    } else if (op === 'remove') delete at[last];
    else at[last] = structuredClone(value);
  }
  return out;
}

// Set the member `key` of `obj`, which sits at `path`, whether or not it is there yet.
export const put = (obj, key, value, ...path) =>
  ({ op: key in obj ? 'replace' : 'add', path: pointer(...path, key), value });
