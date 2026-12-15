import React, { useEffect, useRef, useState } from "react";
import { demonstrations } from "../data/lab.js";
import { calculationFor, readCalculation, replayFrame, stepsFor, virtualWait } from "../data/recruiter-lab.js";
import { LabEvidence } from "./LabEvidence.jsx";
import { Icon } from "../ui/Icons.jsx";

const loadEvidence = () => import("../data/recruiter-evidence.json").then(module => module.default);

export default function RecruiterLab() {
  const [group, selectGroup] = useState(demonstrations[0]);
  const [choice, selectChoice] = useState(group.cases[0][0]);
  const [run, setRun] = useState(null);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [calculation, setCalculation] = useState(null);
  const [elapsed, setElapsed] = useState(0);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const pending = useRef(null);
  const expected = group.cases.find(([id]) => id === choice);
  const caseId = calculationFor(group.key, choice);
  const steps = run ? stepsFor(run) : [];
  const hasNext = step < steps.length - 1;
  const hold = choice === "above_cap" ? 35 : 10;
  const wait = virtualWait(hold, elapsed);

  useEffect(() => () => {
    pending.current?.abort();
    pending.current = null;
  }, []);
  useEffect(() => {
    if (!playing || !hasNext) return;
    const timer = setTimeout(() => setStep(value => value + 1), 850);
    return () => clearTimeout(timer);
  }, [playing, step, hasNext]);

  function reset() {
    pending.current?.abort();
    pending.current = null;
    setRun(null);
    setStep(0);
    setPlaying(false);
    setCalculation(null);
    setElapsed(0);
    setMessage("");
    setBusy("");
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
          setRun(value);
          setStep(0);
          setPlaying(false);
        } else {
          setCalculation(value);
        }
      }
    } catch (error) {
      if (pending.current === controller && !controller.signal.aborted) setMessage(error.message);
    } finally {
      clearTimeout(timeout);
      if (pending.current === controller) {
        if (controller.signal.aborted) setMessage("The request timed out. Try again or use the recorded run.");
        setBusy("");
        pending.current = null;
      }
    }
  }

  function start() {
    perform("recording", async () => {
      const evidence = await loadEvidence();
      const result = evidence[group.key + "_" + choice];
      if (!result) throw new Error("No recorded run is available for this scenario.");
      return result;
    });
  }

  return <div className="lab">
    <form className="lab-panel lab-controls" onSubmit={event => { event.preventDefault(); start(); }}>
      <div className="lab-form-grid">
        <label>Demonstration<select value={group.key} onChange={event => {
          const next = demonstrations.find(item => item.key === event.target.value);
          reset();
          selectGroup(next);
          selectChoice(next.cases[0][0]);
        }}>
          {demonstrations.map((item, index) =>
            <option key={item.key} value={item.key}>{index + 1}. {item.title}</option>)}
        </select></label>
        <label>Subtest<select value={choice} onChange={event => { reset(); selectChoice(event.target.value); }}>
          {group.cases.map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
      </div>
      <div className="lab-objective"><strong>{expected[1]}</strong><p>{group.concept}</p>
        <p><strong>Expected behaviour</strong> {expected[2]}</p>
        <small>Public demonstrations run independently of the live delivery queue.</small>
      </div>
      <div className="lab-buttons">
        <button type="submit" className="button primary" disabled={Boolean(busy)}>
          <Icon name="flask" size={17} />{run ? "Replay demonstration" : "Run demonstration"}
        </button>
        {caseId && <button type="button" className="button" disabled={Boolean(busy)}
          onClick={() => perform("calculation", signal => readCalculation(caseId, signal))}>Run live calculation</button>}
        <button type="button" className="button" onClick={reset}>Reset demonstration</button>
      </div>
      {busy && <p role="status">{busy === "recording" ? "Loading recorded evidence…" : "Calculating…"}</p>}
      {message && <p role="status" className="lab-message">{message}</p>}
    </form>
    {calculation && <section className="lab-panel lab-evidence">
      <h2>Live calculation</h2><p>EventGuard code ran now with fixed synthetic inputs.</p>
      <dl className="lab-stats">{Object.entries(calculation).map(([label, value]) => <div key={label}>
        <dt>{label}</dt><dd>{Array.isArray(value) ? value.join(", ") : value == null ? "—" : String(value)}</dd>
      </div>)}</dl>
    </section>}
    {group.key === "retry_after" && <section className="lab-panel">
      <h2>Browser simulation</h2>
      <p>Advance the virtual clock to see when the receiver’s {hold}-second hold permits another attempt.</p>
      <p role="status">Elapsed {elapsed} s · {wait.eligible ? "Hold satisfied" : wait.remaining + " s remaining"}</p>
      <button type="button" className="button" disabled={wait.eligible}
        onClick={() => setElapsed(value => Math.min(value + 5, hold))}>Advance 5 seconds</button>
    </section>}
    {run && <>
      <section className="lab-panel">
        <h2>Recorded EventGuard run</h2>
        <p>{run.profile}. Replay displays archived observations in order. It creates no new payments.</p>
        <p role="status">Step {step + 1} of {steps.length} · {steps[step].title}</p>
        <div className="lab-buttons" aria-label="Timeline replay controls">
          <button type="button" className="button" disabled={step === 0}
            onClick={() => { setPlaying(false); setStep(value => value - 1); }}>Previous step</button>
          <button type="button" className="button" disabled={!hasNext}
            onClick={() => { setPlaying(false); setStep(value => value + 1); }}>Next step</button>
          <button type="button" className="button" disabled={!hasNext}
            onClick={() => setPlaying(value => !value)}>{playing && hasNext ? "Pause replay" : "Play timeline"}</button>
          <button type="button" className="button" disabled={!hasNext}
            onClick={() => { setPlaying(false); setStep(steps.length - 1); }}>Show final evidence</button>
        </div>
      </section>
      <LabEvidence run={replayFrame(run, steps, step)} recorded />
    </>}
  </div>;
}
