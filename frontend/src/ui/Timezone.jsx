import React, { createContext, useContext, useEffect, useState } from "react";
import { formatTimestamp, normalizeTimezone, parseTimestamp, readTimezone, saveTimezone, TIMEZONE_KEY, TIMEZONES } from "../data/timezone.js";

const TimezoneContext = createContext(null);

export function TimezoneProvider({ children }) {
  const [zone, setZone] = useState(() => {
    try { return readTimezone(window.localStorage); }
    catch { return normalizeTimezone(null); }
  });

  useEffect(() => {
    function sync(event) {
      if (event.key === TIMEZONE_KEY) setZone(normalizeTimezone(event.newValue));
    }
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  function select(next) {
    setZone(next);
    try { saveTimezone(window.localStorage, next); }
    catch { /* Access to localStorage itself can be blocked. */ }
  }

  return <TimezoneContext.Provider value={{ zone, select }}>{children}</TimezoneContext.Provider>;
}

export function useTimezone() {
  return useContext(TimezoneContext);
}

export function Timestamp({ value, format = "clock", showZone = true }) {
  const { zone } = useTimezone();
  const date = parseTimestamp(value);
  if (!date) return "—";
  return <time dateTime={typeof value === "string" ? value : date.toISOString()}
    title={formatTimestamp(date, zone, "full")}>
    {formatTimestamp(date, zone, format, showZone)}
  </time>;
}

export function TimezoneSelector() {
  const { zone, select } = useTimezone();
  return <div className="timezone-toggle" role="radiogroup" aria-label="Display timezone" data-zone={zone} data-timezone-control>
    {Object.keys(TIMEZONES).map(option => <label key={option}>
      <input className="sr-only" type="radio" name="eventguard-timezone" value={option}
        checked={zone === option} onChange={() => select(option)} />
      <span>{option}</span>
    </label>)}
  </div>;
}
