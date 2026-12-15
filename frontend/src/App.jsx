import React, { useCallback, useEffect, useRef, useState } from "react";
import { getAlerts, getCircuits, getEvent, getEvents, getLab, getMetrics, getSummary, retryEvent } from "./data/api.js";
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

  const read = useCallback(async signal => {
    if (page === "events") return getEvents(eventQuery.limit, eventQuery.offset, eventQuery, signal);
    if (page === "alerts") return getAlerts(alertQuery, signal);
    if (page === "metrics") return latestWindows(signal, readOnly);
    if (page === "lab") return getLab(signal);

    const [summary, events, alerts, windows, circuits] = await Promise.all([
      getSummary(signal), getEvents(5, 0, {}, signal), getAlerts({ limit: 3, active: true }, signal), latestWindows(signal, readOnly), getCircuits(signal),
    ]);
    return { summary, events: events.items, alerts: alerts.items, windows, circuits };
  }, [page, eventQuery, alertQuery, readOnly]);

  const queryKey = page + JSON.stringify(page === "events" ? eventQuery : page === "alerts" ? alertQuery : {});
  const live = usePolling(readOnly && page === "lab" ? null : queryKey, read, page === "lab" || readOnly ? 0 : 5000);
  const readDetail = useCallback(signal => getEvent(eventId, signal), [eventId]);
  const previousDetail = lastEvent.current;
  const interval = !previousDetail || previousDetail.id !== eventId || waiting(previousDetail.status) ? 1000 : 5000;
  const details = usePolling(eventId, readDetail, readOnly ? 0 : interval);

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

  const data = live.data;
  const windows = page === "metrics" ? data : data?.windows;
  const chartDate = readOnly && windows?.length ? Date.parse(windows[0].window_end) : live.at;
  const alert = openAlert && (page === "alerts" ? data?.items : data?.alerts)?.find(row => row.id === openAlert.id) || openAlert;
  const pageView = {
    overview: data && <Overview data={data} asOf={chartDate} onSelect={selectEvent} onAlert={setOpenAlert} notify={notify} />,
    events: <Events result={data} filters={eventQuery} setFilters={setEventQuery} initial={initialEvents} error={live.error} refresh={live.refresh} notify={notify} onSelect={selectEvent} />,
    metrics: data && <Metrics windows={data} asOf={chartDate} />,
    lab: readOnly ? <RecruiterLab /> : <TestingLab onSelect={selectEvent} availability={data} availabilityError={live.error} availabilityAt={live.at} onEvents={source => setEventQuery({ ...initialEvents, source: source || "" })} />,
    alerts: <Alerts result={data} filters={alertQuery} setFilters={setAlertQuery} error={live.error} refresh={live.refresh} onSelect={setOpenAlert} />,
  }[page];

  async function refresh() {
    const pending = live.refresh();
    details.refresh();
    const succeeded = await pending;
    if (succeeded === true) notify("Dashboard refreshed.", "success");
    if (succeeded === false) notify("Refresh failed. Please try again.", "error");
  }

  return <>
    <Shell readOnly={readOnly} page={page} justSignedIn={justSignedIn} account={account} collapsed={collapsed} toggleCollapse={() => setCollapsed(value => !value)} mobile={mobile}
      setMobile={setMobile} effects={effects} toggleEffects={() => setEffects(value => !value)} refresh={refresh} loading={live.loading} onSignOut={signOut} signingOut={signingOut}>
      {page !== "lab" && live.at && <div className={"data-freshness" + (live.error ? " stale" : "")} role={live.error ? "status" : undefined}>
        {live.error ? "Stale data. " + live.error + " " : ""}Last updated <Timestamp value={live.at} format="compact" />
      </div>}
      {!pageView ? live.error ?
        <Empty title="Live dashboard unavailable" message={live.error} action={<button className="button" onClick={refresh}>Try again</button>} /> :
        <Skeleton showTitle={page !== "overview"} /> : pageView}
    </Shell>
    {eventId && (details.data ?
      <EventDetail readOnly={readOnly} key={eventId} event={details.data} error={details.error} onClose={() => setEventId(null)} onRetry={retry} notify={notify} /> :
      <Dialog title="Event details" onClose={() => setEventId(null)}>
        <Empty title={details.error ? "Event details unavailable" : "Loading delivery history"}
          message={details.error || "Reading the event and its attempts."}
          action={details.error && <button className="button" onClick={details.refresh}>Try again</button>} />
      </Dialog>)}
    {alert && <AlertDetail key={alert.id} alert={alert} onClose={() => setOpenAlert(null)} notify={notify} />}
    <Toasts items={toasts} remove={remove} />
    <TrailingCursor enabled={effects} layoutKey={page + String(collapsed)} />
  </>;
}
