// A null observation ends the current line. Later points start a new segment.
export function segments(rows, key) {
  const result = [];
  let current = [];
  rows.forEach((row, index) => {
    if (row[key] == null) {
      if (current.length) result.push(current);
      current = [];
    } else current.push([index, row[key]]);
  });
  if (current.length) result.push(current);
  return result;
}

export function scaleMax(rows, keys) {
  const max = Math.max(0, ...rows.flatMap(row => keys.map(key => row[key] ?? 0)));
  if (!max) return keys.some(key => key.endsWith("_rate")) ? .1 : 10;
  const power = 10 ** Math.floor(Math.log10(max));
  return Math.ceil(max / power) * power;
}
