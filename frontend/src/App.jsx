import React, { useCallback, useEffect, useRef, useState } from "react";
import { createMockApi } from "./data/mock.js";
import { Shell, pages } from "./ui/Shell.jsx";
import { Empty, Skeleton, Toasts } from "./ui/Primitives.jsx";
import TrailingCursor from "./ui/TrailingCursor.jsx";
import Overview from "./pages/Overview.jsx";
import Events, { EventDetail } from "./pages/Events.jsx";
import Metrics from "./pages/Metrics.jsx";
import Alerts, { AlertDetail } from "./pages/Alerts.jsx";

const mockApi = createMockApi();
function selectedPage() {
  const hash = location.hash.slice(1);
  return Object.hasOwn(pages, hash) ? hash : "overview";
}
function preference(key, fallback) {
  try { return localStorage.getItem(key) === null ? fallback : localStorage.getItem(key) === "true"; }
  catch { return fallback; }
}

export default function App({ onSignOut, justSignedIn, account }) {
  const [page, setPage] = useState(selectedPage);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [signingOut, setSigningOut] = useState(false);
  const [collapsed, setCollapsed] = useState(() => preference("eventguard.sidebar", false));
  const [effects, setEffects] = useState(() => preference("eventguard.cursor", true));
  const [mobile, setMobile] = useState(false);
  const [eventId, setEventId] = useState(null);
  const [alertId, setAlertId] = useState(null);
  const [toasts, setToasts] = useState([]);
  const timerIds = useRef(new Map());
  const latestRead = useRef(0);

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

  const read = useCallback(async (announce = false) => {
    const requestId = ++latestRead.current;
    setLoading(true);
    setError("");
    try {
      const snapshot = await mockApi.read();
      if (requestId !== latestRead.current) return;
      setData(snapshot);
      if (announce) notify("Demo data refreshed.", "info");
    } catch (failure) {
      if (requestId === latestRead.current) setError(failure.message);
    } finally {
      if (requestId === latestRead.current) setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    read();
    const onNavigate = () => {
      if (location.hash === "#main-content") return;
      setPage(selectedPage());
      setEventId(null); setAlertId(null); setMobile(false);
    };
    addEventListener("hashchange", onNavigate);
    const timers = timerIds.current;
    return () => {
      ++latestRead.current;
      removeEventListener("hashchange", onNavigate);
      timers.forEach(clearTimeout); timers.clear();
    };
  }, [read]);

  useEffect(() => {
    try {
      localStorage.setItem("eventguard.sidebar", String(collapsed));
      localStorage.setItem("eventguard.cursor", String(effects));
    } catch { /* preferences still work for this session */ }
  }, [collapsed, effects]);

  const event = data?.events.find(item => item.id === eventId);
  const alert = data?.alerts.find(item => item.id === alertId);
  async function retry(id, expected) {
    const snapshot = await mockApi.retry(id, { expected_attempt_count: expected });
    setData(snapshot);
  }

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try { await onSignOut(); }
    catch (failure) { notify(failure.message, "error"); }
    finally { setSigningOut(false); }
  }

  const pageView = data && {
    overview: <Overview data={data} onSelect={setEventId} onAlert={setAlertId} notify={notify} />,
    events: <Events events={data.events} notify={notify} onSelect={setEventId} />,
    metrics: <Metrics windows={data.windows} />,
    alerts: <Alerts alerts={data.alerts} onSelect={setAlertId} />,
  }[page];

  return <>
    <Shell page={page} justSignedIn={justSignedIn} account={account} collapsed={collapsed} toggleCollapse={() => setCollapsed(value => !value)} mobile={mobile}
      setMobile={setMobile} effects={effects} toggleEffects={() => setEffects(value => !value)} refresh={() => read(true)} loading={loading} onSignOut={signOut} signingOut={signingOut}>
      {error ? <Empty title="Unable to load the demo" message={error}
        action={<button className="button" onClick={() => read(true)}>Try again</button>} /> : !data ? <Skeleton showTitle={page !== "overview"} /> : pageView}
    </Shell>
    {event && <EventDetail event={event} key={event.id} onClose={() => setEventId(null)} onRetry={retry} notify={notify} />}
    {alert && <AlertDetail alert={alert} onClose={() => setAlertId(null)} notify={notify} />}
    <Toasts items={toasts} remove={remove} />
    <TrailingCursor enabled={effects} layoutKey={page + String(collapsed)} />
  </>;
}
