export const TIMEZONE_KEY = "eventguard.timezone";
export const DEFAULT_TIMEZONE = "IST";
export const TIMEZONES = { IST: "Asia/Kolkata", UTC: "UTC" };

export function normalizeTimezone(zone) {
  return Object.hasOwn(TIMEZONES, zone) ? zone : DEFAULT_TIMEZONE;
}

export function readTimezone(storage) {
  try { return normalizeTimezone(storage.getItem(TIMEZONE_KEY)); }
  catch { return DEFAULT_TIMEZONE; }
}

export function saveTimezone(storage, zone) {
  try { storage.setItem(TIMEZONE_KEY, normalizeTimezone(zone)); }
  catch { /* The setting still works for this session. */ }
}

const time = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
const options = {
  minute: time,
  clock: { ...time, second: "2-digit" },
  date: { day: "2-digit", month: "short" },
  dateYear: { day: "2-digit", month: "short", year: "numeric" },
};
const formatters = Object.fromEntries(Object.entries(TIMEZONES).map(([zone, timeZone]) => [
  zone,
  Object.fromEntries(Object.entries(options).map(([name, parts]) => [
    name, new Intl.DateTimeFormat("en-GB", { timeZone, ...parts }),
  ])),
]));

export function parseTimestamp(value) {
  if (value == null || value === "") return null;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date : null;
}

export function formatTimestamp(value, zone, format = "clock", showZone = true) {
  const date = parseTimestamp(value);
  if (!date) return "—";
  const selected = normalizeTimezone(zone);
  const fields = formatters[selected];
  const combinations = {
    compact: ["date", "clock"],
    compactMinute: ["date", "minute"],
    full: ["dateYear", "clock"],
    header: ["dateYear", "minute"],
  };
  const parts = combinations[format] ?? [format];
  return parts.map(part => fields[part].format(date)).join(" · ") + (showZone ? " " + selected : "");
}
