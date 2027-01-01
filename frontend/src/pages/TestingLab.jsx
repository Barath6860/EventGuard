import { streamUrl } from "../data/stream.js";
import React, { useCallback, useEffect, useState } from "react";
import { getLabRun, labCommand } from "../data/api.js";
import { demonstrations, terminalStates } from "../data/lab.js";
import { usePolling } from "../data/usePolling.js";
import { Timestamp } from "../ui/Timezone.jsx";
import { Icon } from "../ui/Icons.jsx";
import { LabEvidence } from "./LabEvidence.jsx";

const storageKey = "eventguard.lab.run";

function remember(value) {
  try {
    if (value) sessionStorage.setItem(storageKey, value);
    return sessionStorage.getItem(storageKey);
  } catch { return null; }
}

export default function TestingLab({ onSelect, onEvents, availability, availabilityError, availabilityAt }) {
  const [group, setGroup] = useState(demonstrations[0]);
  const [selected, setSelected] = useState(group.cases[0][0]);
  const [count, setCount] = useState(6);
  const [delay, setDelay] = useState(10);
  const [run, setRun] = useState(null);
  const [known, setKnown] = useState(remember);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastRefresh, setLastRefresh] = useState(null);
  const active = run && !terminalStates.has(run.status);
  const runId = active ? run.id : null;
  const read = useCallback(signal => getLabRun(runId, signal), [runId]);
  const live = usePolling(runId, read, 650, streamUrl("run", { item_id: runId }));
  const expected = group.cases.find(([id]) => id === selected);
  const canCount = ["anomaly", "eligibility"].includes(group.key) && !["empty", "sparse"].includes(selected);
  const canDelay = ["rate_limit", "within_cap", "above_cap"].includes(selected);

  useEffect(() => {
    if (!availability) return;
    const snapshot = availability.run;
    setLastRefresh(previous => Math.max(previous ?? 0, availabilityAt));
    setRun(previous => {
      if (!snapshot) return null;
      if (previous?.id === snapshot.id && terminalStates.has(previous.status)) return previous;
      return snapshot;
    });
    if (snapshot) setKnown(remember(snapshot.id));
  }, [availability, availabilityAt]);

  useEffect(() => {
    if (live.data?.id !== runId || !live.data) return;
    setRun(live.data);
    setLastRefresh(previous => Math.max(previous ?? 0, live.at));
  }, [live.data, live.at, runId]);

  useEffect(() => {
    if (runId && live.error?.includes("the run was interrupted")) {
      setRun(previous => previous?.id === runId ? {
        ...previous, status: "INTERRUPTED", action: null,
        stage: "The server lost this run state. Already accepted events remain in Events.",
      } : previous);
    }
  }, [runId, live.error]);

  function choose(key) {
    const choice = demonstrations.find(item => item.key === key);
    setGroup(choice);
    setSelected(choice.cases[0][0]);
    setCount(6);
    setDelay(10);
    setMessage("");
  }

  async function act(command, body = {}) {
    setBusy(true);
    setMessage("");
    try {
      const result = await labCommand(command, body);
      if (result.id) {
        setRun(result);
        setKnown(remember(result.id));
      } else if (result.message) setMessage(result.message);
      setLastRefresh(Date.now());
      if (command !== "runs") live.refresh();
    } catch (error) {
      setMessage(error.message);
    } finally { setBusy(false); }
  }

  return <div className="lab">
    <section className="lab-panel lab-receiver" aria-label="Receiver availability">
      <div><strong>Configured receiver</strong><code>{availability?.destination ?? "—"}</code></div>
      <span className="lab-state" data-available={availability?.receiver?.available}>
        {availability?.receiver?.available ? "Receiver reachable" : availability ? "Receiver unavailable" : "Checking receiver"}
      </span>
      {lastRefresh && <small>{active && (live.streaming ? "Live · " : "Polling · ")}Last refreshed <Timestamp value={lastRefresh} format="compact" /></small>}
    </section>
    {availabilityError && <p role="alert" className="lab-message">Could not refresh Testing Lab. {availabilityError}</p>}
    {message && <p role="status" className="lab-message">{message}</p>}
    {live.error && <p role="alert" className="lab-message">Progress unavailable. {live.error} Last verified evidence is shown below.</p>}
    {availability && !availability.enabled && <p role="status" className="lab-message">Testing Lab is disabled. Enable local demonstration mode to run experiments.</p>}
    {known && availability?.enabled && !run && <p role="status" className="lab-message">Interrupted. This run is no longer in memory. Its accepted events are available in Events.</p>}
    <form className="lab-panel lab-controls" onSubmit={event => {
      event.preventDefault();
      act("runs", { group: group.key, case: selected,
        ...(canCount ? { count: Number(count) } : {}), ...(canDelay ? { retry_after: Number(delay) } : {}) });
    }}>
      <div className="lab-form-grid">
        <label>Demonstration<select aria-label="Demonstration" value={group.key} onChange={e => choose(e.target.value)} disabled={active || busy}>
          {demonstrations.map((d, index) => <option key={d.key} value={d.key}>{index + 1}. {d.title}</option>)}
        </select></label>
        <label>Subtest<select aria-label="Subtest" value={selected} disabled={active || busy} onChange={e => {
          setSelected(e.target.value);
          setCount(e.target.value === "timeouts" ? 5 : 6);
          setDelay(e.target.value === "above_cap" ? 35 : 10);
        }}>{group.cases.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></label>
      </div>
      <div className="lab-objective"><strong>{expected?.[1]}</strong><p>{expected?.[2]}</p><small>{group.concept}</small></div>
      {group.key === "durability" && <p className="lab-message">Use a dedicated local demo worker. Confirm the interruption in its external harness. The dashboard has no process-control access.</p>}
      {(canCount || canDelay) && <details open={canDelay}><summary>Advanced settings</summary>
        <div className="lab-form-grid">
          {canCount && <label>Test payments<input type="number" min="5" max="8" value={count} disabled={active || busy} onChange={e => setCount(e.target.value)} required /></label>}
          {canDelay && <label>Retry-After (seconds)<input type="number" min={selected === "above_cap" ? 31 : 5}
            max={selected === "above_cap" ? 55 : 30} value={delay} disabled={active || busy} onChange={e => setDelay(e.target.value)} required /></label>}
        </div>
      </details>}
      <div className="lab-buttons">
        <button className="button primary" type="submit" disabled={!availability?.enabled || !availability?.receiver?.available || active || busy}>
          <Icon name="flask" size={17} />Run demonstration
        </button>
        {active && <button className="button" type="button" disabled={busy} onClick={() => act("runs/" + run.id + "/cancel")}>Cancel run</button>}
        <button className="button" type="button" disabled={!availability?.enabled || busy} onClick={() => act("reset")}>Restore normal mode</button>
      </div>
      <details><summary>Delivery policy</summary><p>HTTP 429, 502, 503 and 504 are retryable by default, along with
        connection errors and timeouts. HTTP 500 requires the worker opt-in. The receiver has no separate 500, 502 or 504 fault modes.</p></details>
      {!run && <small>Not started</small>}
    </form>
    {run && <LabEvidence run={run} onSelect={onSelect} busy={busy} onVerify={() => act("runs/" + run.id + "/verify")} />}
    <nav className="lab-links" aria-label="Related monitoring pages">
      <a href="#events" onClick={() => onEvents(run?.source)}>Events</a>
      <a href="#metrics">Metrics</a>
      <a href="#alerts">Anomaly Alerts</a>
    </nav>
  </div>;
}
