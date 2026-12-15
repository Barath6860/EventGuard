import React, { useEffect, useRef, useState } from "react";
import { demonstrations } from "../data/lab.js";
import { calculationFor, formatRecordedRun, readCalculation, virtualWait } from "../data/recruiter-lab.js";
import { LabEvidence } from "./LabEvidence.jsx";
import { Icon } from "../ui/Icons.jsx";

const loadEvidence = () => import("../data/recruiter-evidence.json").then(module => module.default);

export default function RecruiterLab({
  labState,
  setLabState,
  sessionExecutions = [],
  onExecuteScenario,
  onResetSession,
  onSelect,
  onEvents,
}) {
  const [localState, setLocalState] = useState(() => ({
    groupKey: demonstrations[0].key,
    choice: demonstrations[0].cases[0][0],
    activeExecution: null,
    calculation: null,
    elapsed: 0,
  }));
  const state = labState || localState;
  const updateState = setLabState || setLocalState;
  const group = demonstrations.find(item => item.key === state.groupKey) || demonstrations[0];
  const choice = group.cases.some(([id]) => id === state.choice) ? state.choice : group.cases[0][0];

  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const pending = useRef(null);
  const expected = group.cases.find(([id]) => id === choice);
  const caseId = calculationFor(group.key, choice);
  const hold = choice === "above_cap" ? 35 : 10;
  const wait = virtualWait(hold, state.elapsed || 0);

  useEffect(() => () => {
    pending.current?.abort();
    pending.current = null;
  }, []);

  function resetCurrent() {
    pending.current?.abort();
    pending.current = null;
    updateState(current => ({
      ...current,
      activeExecution: null,
      calculation: null,
      elapsed: 0,
    }));
    setMessage("");
    setBusy("");
  }

  function resetAllSession() {
    resetCurrent();
    onResetSession?.();
  }

  async function perform(action, work) {
    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    const timeout = setTimeout(() => controller.abort(), 3500);
    setBusy(action);
    setMessage("");
    try {
      const value = await work(controller.signal);
      if (pending.current === controller && !controller.signal.aborted) {
        if (action === "recording") {
          const execution = onExecuteScenario ? onExecuteScenario(value) : { run: value, events: [] };
          updateState(current => ({ ...current, activeExecution: execution }));
        } else {
          updateState(current => ({ ...current, calculation: value }));
        }
      }
    } catch (error) {
      if (pending.current === controller && !controller.signal.aborted) setMessage(error.message);
    } finally {
      clearTimeout(timeout);
      if (pending.current === controller) {
        if (controller.signal.aborted) setMessage("The request timed out. Try again.");
        setBusy("");
        pending.current = null;
      }
    }
  }

  function start() {
    perform("recording", async () => {
      const evidence = await loadEvidence();
      const result = evidence[group.key + "_" + choice];
      if (!result) throw new Error("No verification evidence is available for this scenario.");
      return result;
    });
  }

  const activeExecution = state.activeExecution;
  const displayRun = activeExecution ? formatRecordedRun(activeExecution.run) : null;
  const demoIdByOriginal = activeExecution
    ? Object.fromEntries((activeExecution.events || []).map(event => [event.original_id || event.id, event.id]))
    : {};
  const sessionEventCount = sessionExecutions.reduce((sum, exec) => sum + (exec.events?.length || 0), 0);
  const sessionAlertCount = sessionExecutions.filter(exec => exec.alert?.active).length;

  return <div className="lab">
    <form className="lab-panel lab-controls" onSubmit={event => { event.preventDefault(); start(); }}>
      <div className="lab-form-grid">
        <label>Demonstration<select value={group.key} onChange={event => {
          const next = demonstrations.find(item => item.key === event.target.value);
          pending.current?.abort();
          pending.current = null;
          setMessage("");
          setBusy("");
          updateState({
            groupKey: next.key,
            choice: next.cases[0][0],
            activeExecution: null,
            calculation: null,
            elapsed: 0,
          });
        }}>
          {demonstrations.map((item, index) =>
            <option key={item.key} value={item.key}>{index + 1}. {item.title}</option>)}
        </select></label>
        <label>Subtest<select value={choice} onChange={event => {
          const nextChoice = event.target.value;
          pending.current?.abort();
          pending.current = null;
          setMessage("");
          setBusy("");
          updateState(current => ({
            ...current,
            choice: nextChoice,
            activeExecution: null,
            calculation: null,
            elapsed: 0,
          }));
        }}>
          {group.cases.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
      </div>
      <div className="lab-objective"><strong>{expected[1]}</strong><p>{group.concept}</p>
        <p><strong>Expected behaviour</strong> {expected[2]}</p>
        <small>Scenario runs use archived synthetic EventGuard verification traces synced to your isolated browser session without writing to PostgreSQL.</small>
      </div>
      <div className="lab-buttons">
        <button type="submit" className="button primary" disabled={Boolean(busy)}>
          <Icon name="flask" size={17} />Run demonstration
        </button>
        {caseId && <button type="button" className="button" disabled={Boolean(busy)}
          onClick={() => perform("calculation", signal => readCalculation(caseId, signal))}>Run live calculation</button>}
        <button type="button" className="button" onClick={resetCurrent}>Reset scenario</button>
        {sessionExecutions.length > 0 && <button type="button" className="button" onClick={resetAllSession}>
          Reset session demo ({sessionExecutions.length})
        </button>}
      </div>
      {busy && <p role="status">{busy === "recording" ? "Executing scenario…" : "Calculating…"}</p>}
      {message && <p role="status" className="lab-message">{message}</p>}
      {sessionExecutions.length > 0 && <p className="lab-session-note" role="status">
        Session activity: {sessionExecutions.length} {sessionExecutions.length === 1 ? "run" : "runs"} · {sessionEventCount} {sessionEventCount === 1 ? "event" : "events"} · {sessionAlertCount} active {sessionAlertCount === 1 ? "alert" : "alerts"} reflected across Overview, Events, Metrics and Anomaly Alerts.
      </p>}
    </form>
    {state.calculation && <section className="lab-panel lab-evidence">
      <h2>Live calculation</h2><p>EventGuard Python code ran now with fixed synthetic inputs (no database or queue write).</p>
      <dl className="lab-stats">{Object.entries(state.calculation).map(([label, value]) => <div key={label}>
        <dt>{label}</dt><dd>{Array.isArray(value) ? value.join(", ") : value == null ? "—" : String(value)}</dd>
      </div>)}</dl>
    </section>}
    {group.key === "retry_after" && <section className="lab-panel">
      <h2>Browser simulation</h2>
      <p>Advance the virtual clock to see when the receiver’s {hold}-second hold permits another attempt.</p>
      <p role="status">Elapsed {state.elapsed || 0} s · {wait.eligible ? "Hold satisfied" : wait.remaining + " s remaining"}</p>
      <button type="button" className="button" disabled={wait.eligible}
        onClick={() => updateState(current => ({ ...current, elapsed: Math.min((current.elapsed || 0) + 5, hold) }))}>Advance 5 seconds</button>
    </section>}
    {displayRun && <LabEvidence run={displayRun} recorded
      onSelect={onSelect ? id => onSelect(demoIdByOriginal[id] || id) : undefined} />}
    <nav className="lab-links" aria-label="Related monitoring pages">
      <a href="#overview">Overview</a>
      <a href="#events" onClick={() => onEvents?.(activeExecution?.events?.[0]?.source)}>Events</a>
      <a href="#metrics">Metrics</a>
      <a href="#alerts">Anomaly Alerts</a>
    </nav>
  </div>;
}
