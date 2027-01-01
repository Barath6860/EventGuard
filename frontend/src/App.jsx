import { streamUrl } from "./data/stream.js";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getAlerts, getCircuits, getEvent, getEvents, getLab, getMetrics, getOverview, getSummary, receiverDestination, retryEvent } from "./data/api.js";
import {
  appendDemoExecution,
  buildDemoState,
  createSessionExecution,
  filterDemoAlerts,
  filterDemoEvents,
  mergeCircuits,
  mergePaginatedItems,
  mergeSummary,
  mergeWindows,
  occupiedWindowStartSet,
} from "./data/demo-session.js";
import { demonstrations } from "./data/lab.js";
import { usePolling } from "./data/usePolling.js";
import { Shell, pages } from "./ui/Shell.jsx";
import { Dialog, Empty, Skeleton, Toasts } from "./ui/Primitives.jsx";
import { Timestamp } from "./ui/Timezone.jsx";
import TestingLab from "./pages/TestingLab.jsx";
import RecruiterLab from "./pages/RecruiterLab.jsx";
import TrailingCursor from "./ui/TrailingCursor.jsx";
import Overview from "./pages/Overview.jsx";
import Events, { EventDetail } from "./pages/Events.jsx";
import Metrics from "./pages/Metrics.jsx";
import Alerts, { AlertDetail } from "./pages/Alerts.jsx";

const initialEvents = { status: "", source: "", event_type: "", limit: 10, offset: 0 };
const initialAlerts = { active: "", model_version: "", limit: 20, offset: 0 };
const waiting = status => ["PENDING", "RETRY_SCHEDULED", "IN_PROGRESS"].includes(status);

async function latestWindows(signal, readOnly) {
  if (readOnly) return (await getMetrics({ limit: 60 }, signal)).items;
  const end = Math.floor(Date.now() / 60_000) * 60_000;
  const start = end - 60 * 60_000;
  const page = await getMetrics({ start_at: new Date(start).toISOString(), end_at: new Date(end).toISOString() }, signal);
  return page.items;
}
function selectedPage() {
  const hash = location.hash.slice(1);
  return Object.hasOwn(pages, hash) ? hash : "overview";
}
function preference(key, fallback) {
  try { return localStorage.getItem(key) === null ? fallback : localStorage.getItem(key) === "true"; }
  catch { return fallback; }
}
function initialLabState() {
  return {
    groupKey: demonstrations[0].key,
    choice: demonstrations[0].cases[0][0],
    activeExecution: null,
    calculation: null,
    elapsed: 0,
  };
}

export default function App({ onSignOut, justSignedIn, account, readOnly = false }) {
  const [page, setPage] = useState(() => selectedPage());
  const [eventQuery, setEventQuery] = useState(initialEvents);
  const [alertQuery, setAlertQuery] = useState(initialAlerts);
  const [signingOut, setSigningOut] = useState(false);
  const [collapsed, setCollapsed] = useState(() => preference("eventguard.sidebar", false));
  const [effects, setEffects] = useState(() => preference("eventguard.cursor", true));
  const [mobile, setMobile] = useState(false);
  const [eventId, setEventId] = useState(null);
  const [openAlert, setOpenAlert] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [demoExecutions, setDemoExecutions] = useState([]);
  const [labUiState, setLabUiState] = useState(initialLabState);
  const [dbWindowsSnapshot, setDbWindowsSnapshot] = useState([]);
  const nextExecNumber = useRef(1);
  const timerIds = useRef(new Map());
  const lastEvent = useRef(null);

  const remove = useCallback(id => {
    clearTimeout(timerIds.current.get(id));
    timerIds.current.delete(id);
    setToasts(items => items.filter(item => item.id !== id));
  }, []);
  const notify = useCallback((message, tone = "info") => {
    const id = crypto.randomUUID();
    setToasts(items => [...items, { message, tone, id }]);
    timerIds.current.set(id, setTimeout(() => remove(id), 4000));
  }, [remove]);

  const demoState = useMemo(
    () => (readOnly ? buildDemoState(demoExecutions, dbWindowsSnapshot, receiverDestination) : null),
    [readOnly, demoExecutions, dbWindowsSnapshot],
  );

  const executeDemoScenario = useCallback(rawRun => {
    const execNumber = nextExecNumber.current;
    nextExecNumber.current += 1;
    const occupied = occupiedWindowStartSet(demoExecutions, dbWindowsSnapshot);
    const execution = createSessionExecution(rawRun, execNumber, Date.now(), occupied, receiverDestination);
    setDemoExecutions(previous => appendDemoExecution(previous, execution));
    return execution;
  }, [demoExecutions, dbWindowsSnapshot]);

  const resetDemoSession = useCallback(() => {
    setDemoExecutions([]);
    setLabUiState(current => ({ ...current, activeExecution: null, calculation: null, elapsed: 0 }));
    setEventId(current => (current && String(current).startsWith("demo-") ? null : current));
    setOpenAlert(current => (current?.is_demo ? null : current));
    notify("Session demo activity reset. Persisted database records are unchanged.", "info");
  }, [notify]);

  const demoEventCount = demoState?.events.length ?? 0;
  const demoAlertCount = demoState?.alerts.length ?? 0;

  const read = useCallback(async signal => {
    if (page === "events") {
      if (readOnly && demoState && demoState.events.length > 0) {
        const filteredDemo = filterDemoEvents(demoState.events, eventQuery);
        const demoSlice = filteredDemo.slice(eventQuery.offset, eventQuery.offset + eventQuery.limit);
        const remaining = eventQuery.limit - demoSlice.length;
        const dbOffset = Math.max(0, eventQuery.offset - filteredDemo.length);
        return getEvents(remaining > 0 ? remaining : 1, dbOffset, eventQuery, signal);
      }
      return getEvents(eventQuery.limit, eventQuery.offset, eventQuery, signal);
    }
    if (page === "alerts") {
      if (readOnly && demoState && demoState.alerts.length > 0) {
        const filteredDemo = filterDemoAlerts(demoState.alerts, alertQuery);
        const demoSlice = filteredDemo.slice(alertQuery.offset, alertQuery.offset + alertQuery.limit);
        const remaining = alertQuery.limit - demoSlice.length;
        const dbOffset = Math.max(0, alertQuery.offset - filteredDemo.length);
        return getAlerts({ ...alertQuery, limit: remaining > 0 ? remaining : 1, offset: dbOffset }, signal);
      }
      return getAlerts(alertQuery, signal);
    }
    if (page === "metrics") return latestWindows(signal, readOnly);
    if (page === "lab") return getLab(signal);

    if (!readOnly) return getOverview(signal);

    // The public demo uses its own restricted routes and has no SSE fallback.
    const [summary, events, alerts, windows, circuits] = await Promise.all([
      getSummary(signal), getEvents(5, 0, {}, signal), getAlerts({ limit: 3, active: true }, signal), latestWindows(signal, readOnly), getCircuits(signal),
    ]);
    return { summary, events: events.items, alerts: alerts.items, windows, circuits };
  }, [page, eventQuery, alertQuery, readOnly, demoState]);

  const queryKey = page + JSON.stringify(
    page === "events" ? { ...eventQuery, demoCount: readOnly ? demoEventCount : 0 } :
    page === "alerts" ? { ...alertQuery, demoCount: readOnly ? demoAlertCount : 0 } :
    {},
  );
  const filters = page === "events" ? eventQuery : page === "alerts" ? alertQuery : { destination: receiverDestination };
  const stream = readOnly || page === "lab" ? null : streamUrl(page, filters);
  const live = usePolling(readOnly && page === "lab" ? null : queryKey, read, page === "lab" || readOnly ? 0 : 5000, stream);

  useEffect(() => {
    if (!readOnly || !live.data) return;
    const windows = page === "metrics" ? live.data : page === "overview" ? live.data.windows : null;
    if (Array.isArray(windows)) {
      setDbWindowsSnapshot(windows);
    }
  }, [readOnly, page, live.data]);

  const demoEvent = readOnly && eventId ? demoState?.eventsById.get(eventId) ?? null : null;
  const readDetail = useCallback(signal => getEvent(eventId, signal), [eventId]);
  const previousDetail = lastEvent.current;
  const interval = !previousDetail || previousDetail.id !== eventId || waiting(previousDetail.status) ? 1000 : 5000;
  const details = usePolling(eventId && !demoEvent ? eventId : null, readDetail, readOnly ? 0 : interval,
    readOnly ? null : streamUrl("detail", { item_id: eventId }));

  useEffect(() => {
    const event = details.data;
    if (!event) return;
    const previous = lastEvent.current;
    lastEvent.current = event;
    if (previous?.id !== event.id || !waiting(previous.status)) return;
    if (event.status === "DELIVERED" && event.attempt_count > 1) notify("Delivery recovered for " + event.event_key + ".", "success");
    if (event.status === "FAILED") notify("Delivery ended in failure for " + event.event_key + ".", "error");
  }, [details.data, notify]);

  useEffect(() => {
    const onNavigate = () => {
      if (location.hash === "#main-content") return;
      setPage(selectedPage());
      setEventId(null); setOpenAlert(null); setMobile(false);
      lastEvent.current = null;
    };
    addEventListener("hashchange", onNavigate);
    const timers = timerIds.current;
    return () => {
      removeEventListener("hashchange", onNavigate);
      timers.forEach(clearTimeout); timers.clear();
    };
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("eventguard.sidebar", String(collapsed));
      localStorage.setItem("eventguard.cursor", String(effects));
    } catch { /* preferences still work for this session */ }
  }, [collapsed, effects]);

  function selectEvent(id) {
    lastEvent.current = null;
    setEventId(id);
  }

  async function retry(id, expected) {
    try {
      return await retryEvent(id, expected);
    } finally {
      details.refresh();
      live.refresh();
    }
  }

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try { await onSignOut(); }
    catch (failure) { notify(failure.message, "error"); }
    finally { setSigningOut(false); }
  }

  const rawData = live.data;
  const data = useMemo(() => {
    if (!readOnly || !demoState || !rawData) return rawData;
    if (page === "overview" && rawData.summary) {
      return {
        summary: mergeSummary(rawData.summary, demoState),
        events: [...demoState.events, ...rawData.events]
          .sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at))
          .slice(0, 5),
        alerts: [...demoState.alerts.filter(item => item.active), ...rawData.alerts]
          .sort((left, right) => Date.parse(right.first_detected_at) - Date.parse(left.first_detected_at))
          .slice(0, 3),
        windows: mergeWindows(rawData.windows, demoState.windows),
        circuits: mergeCircuits(rawData.circuits, demoState),
      };
    }
    if (page === "events" && rawData.items) {
      return mergePaginatedItems(filterDemoEvents(demoState.events, eventQuery), eventQuery.offset, eventQuery.limit, rawData);
    }
    if (page === "metrics" && Array.isArray(rawData)) {
      return mergeWindows(rawData, demoState.windows);
    }
    if (page === "alerts" && rawData.items) {
      return mergePaginatedItems(filterDemoAlerts(demoState.alerts, alertQuery), alertQuery.offset, alertQuery.limit, rawData);
    }
    return rawData;
  }, [readOnly, demoState, rawData, page, eventQuery, alertQuery]);

  const windows = page === "metrics" ? data : data?.windows;
  const chartDate = readOnly && windows?.length ? Date.parse(windows[0].window_end) : live.at;
  const alert = openAlert && (page === "alerts" ? data?.items : data?.alerts)?.find(row => row.id === openAlert.id) || openAlert;
  const activeEventDetail = demoEvent || details.data;

  const pageView = {
    overview: data && <Overview data={data} asOf={chartDate} onSelect={selectEvent} onAlert={setOpenAlert} notify={notify} />,
    events: <Events result={data} filters={eventQuery} setFilters={setEventQuery} initial={initialEvents} error={live.error} refresh={live.refresh} notify={notify} onSelect={selectEvent} />,
    metrics: data && <Metrics windows={data} asOf={chartDate} circuitSummary={demoState?.circuitSummary} />,
    lab: readOnly
      ? <RecruiterLab
        labState={labUiState}
        setLabState={setLabUiState}
        sessionExecutions={demoExecutions}
        onExecuteScenario={executeDemoScenario}
        onResetSession={resetDemoSession}
        onSelect={selectEvent}
        onEvents={source => setEventQuery({ ...initialEvents, source: source || "" })}
      />
      : <TestingLab onSelect={selectEvent} availability={data} availabilityError={live.error} availabilityAt={live.at} onEvents={source => setEventQuery({ ...initialEvents, source: source || "" })} />,
    alerts: <Alerts result={data} filters={alertQuery} setFilters={setAlertQuery} error={live.error} refresh={live.refresh} onSelect={setOpenAlert} />,
  }[page];

  async function refresh() {
    const pending = live.refresh();
    if (!demoEvent) details.refresh();
    const succeeded = await pending;
    if (succeeded === true) notify("Dashboard refreshed.", "success");
    if (succeeded === false) notify("Refresh failed. Please try again.", "error");
  }

  return <>
    <Shell readOnly={readOnly} page={page} justSignedIn={justSignedIn} account={account} collapsed={collapsed} toggleCollapse={() => setCollapsed(value => !value)} mobile={mobile}
      setMobile={setMobile} effects={effects} toggleEffects={() => setEffects(value => !value)} refresh={refresh} loading={live.loading} onSignOut={signOut} signingOut={signingOut}>
      {readOnly && page !== "lab" && demoExecutions.length > 0 && (
        <div className="session-demo-bar panel" role="status">
          <span>
            <strong>Session demo active:</strong> {demoExecutions.length} {demoExecutions.length === 1 ? "scenario" : "scenarios"} ·{" "}
            {demoState.events.length} {demoState.events.length === 1 ? "event" : "events"} · {demoState.activeAlertCount} active{" "}
            {demoState.activeAlertCount === 1 ? "alert" : "alerts"} (isolated to this browser session)
          </span>
          <div className="session-demo-actions">
            <a className="button subtle" href="#lab">Testing Lab</a>
            <button type="button" className="button" onClick={resetDemoSession}>Reset session demo</button>
          </div>
        </div>
      )}
      {page !== "lab" && live.at && <div className={"data-freshness" + (live.error ? " stale" : "")} role={live.error ? "status" : undefined}>
        {live.error ? "Stale data. " + live.error + " " : ""}{!readOnly && (live.streaming ? "Live · " : "Polling · ")}Last updated <Timestamp value={live.at} format="compact" />
      </div>}
      {!pageView ? live.error ?
        <Empty title="Live dashboard unavailable" message={live.error} action={<button className="button" onClick={refresh}>Try again</button>} /> :
        <Skeleton showTitle={page !== "overview"} /> : pageView}
    </Shell>
    {eventId && (activeEventDetail ?
      <EventDetail readOnly={readOnly} key={eventId} event={activeEventDetail} error={demoEvent ? "" : details.error} onClose={() => setEventId(null)} onRetry={retry} notify={notify} /> :
      <Dialog title="Event details" onClose={() => setEventId(null)}>
        <Empty title={details.error ? "Event details unavailable" : "Loading delivery history"}
          message={details.error || "Reading the event and its attempts."}
          action={details.error && <button className="button" onClick={details.refresh}>Try again</button>} />
      </Dialog>)}
    {alert && <AlertDetail key={alert.id} alert={alert} onClose={() => setOpenAlert(null)} notify={notify}
      onSelectEvent={id => { setOpenAlert(null); selectEvent(id); }} />}
    <Toasts items={toasts} remove={remove} />
    <TrailingCursor enabled={effects} layoutKey={page + String(collapsed)} />
  </>;
}
