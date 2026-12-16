// What changed between two texts, by lines: [[' ' | '-' | '+' | '…', line]], with the lines around each change.
const AROUND = 2;

export function lineDiff(before, after) {
  const a = before.split('\n'), b = after.split('\n');
  let from = 0;
  while (from < a.length && from < b.length && a[from] === b[from]) from += 1;
  let tail = 0;
  while (tail < a.length - from && tail < b.length - from && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail += 1;
  const x = a.slice(from, a.length - tail), y = b.slice(from, b.length - tail);
  // long[i][j]: the most lines x from i on and y from j on have in common, in order
  const long = Array.from({ length: x.length + 1 }, () => new Uint32Array(y.length + 1));
  for (let i = x.length - 1; i >= 0; i -= 1) {
    for (let j = y.length - 1; j >= 0; j -= 1) long[i][j] = x[i] === y[j] ? long[i + 1][j + 1] + 1 : Math.max(long[i + 1][j], long[i][j + 1]);
  }
  const all = a.slice(0, from).map(line => [' ', line]);
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { all.push([' ', x[i]]); i += 1; j += 1; }
    else if (j === y.length || (i < x.length && long[i + 1][j] >= long[i][j + 1])) { all.push(['-', x[i]]); i += 1; }
    else { all.push(['+', y[j]]); j += 1; }
  }
  all.push(...a.slice(a.length - tail).map(line => [' ', line]));
  const near = new Set();
  all.forEach(([kind], n) => { if (kind !== ' ') for (let k = n - AROUND; k <= n + AROUND; k += 1) near.add(k); });
  return all.flatMap((row, n) => (near.has(n) ? [row] : near.has(n - 1) || (n === 0 && near.size) ? [['…', '']] : []));
}
