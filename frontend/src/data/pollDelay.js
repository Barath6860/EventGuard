// Milliseconds. A reconnect may cancel the first backup read entirely.
export function pollDelay(interval, failures, phase = "repeat", random = Math.random) {
  if (phase === "initial") return Math.round(random() * Math.min(interval, 1500));
  if (phase === "interrupted") return Math.round(random() * Math.min(interval * 6, 30000));
  if (!failures) return Math.round(interval * (0.8 + random() * 0.4));
  const ceiling = Math.min(30000, Math.max(interval, 2000) * 2 ** Math.min(failures, 5));
  return Math.round(ceiling * (0.5 + random() * 0.5));
}
