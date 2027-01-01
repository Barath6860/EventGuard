import React, { useMemo, useState } from "react";
import { METRICS, recentWindows } from "../data/monitoring.js";
import { Icon } from "../ui/Icons.jsx";
import { Distribution, TrendChart } from "../ui/Charts.jsx";
import { Counter, Empty, Range, SectionHead } from "../ui/Primitives.jsx";
import { EventsTable } from "./Events.jsx";
import { AlertPreview } from "./Alerts.jsx";
import { Timestamp } from "../ui/Timezone.jsx";
import "./circuit.css";

function CircuitCard({ circuit }) {
  const state = circuit.state.replace("_", "-");
  return <section className="panel circuit-panel" aria-label={"Circuit breaker for " + circuit.destination_id}>
    <SectionHead title="Circuit breaker" description={circuit.destination_id}
      actions={<strong className="circuit-state" data-state={circuit.state}>{state}</strong>} />
    <dl className="circuit-facts">
      <div><dt>Qualifying failures</dt><dd>{circuit.failure_count} / {circuit.failure_threshold}</dd></div>
      <div><dt>Cooldown</dt><dd>{circuit.cooldown_remaining_seconds
        ? circuit.cooldown_remaining_seconds + " s remaining"
        : circuit.probe_until ? "Probe in progress" : circuit.state === "CLOSED" ? "—" : "Ready for eligible probe"}</dd></div>
      <div><dt>Next probe allowed</dt><dd><Timestamp value={circuit.next_probe_at} /></dd></div>
      <div><dt>Last transition</dt><dd><Timestamp value={circuit.transitioned_at} /></dd></div>
      <div><dt>Eligible events deferred</dt><dd>{circuit.deferred_events}</dd></div>
      {circuit.session_probes > 0 && <div><dt>Session demo probes</dt><dd>{circuit.session_probes} ({circuit.session_probe_successes} ok / {circuit.session_probe_failures} failed)</dd></div>}
    </dl>
  </section>;
}

function SummaryCard({ label, value, description, icon, tone, suffix, decimals, index }) {
  return <article className="summary-card panel" data-cursor-card style={{ "--item": index, "--accent": "var(--" + tone + ")" }}>
    <div className="summary-label"><span className={"metric-icon " + tone}><Icon name={icon} size={18} /></span><span>{label}</span></div>
    <strong className="summary-number"><Counter value={value} suffix={suffix} decimals={decimals} /></strong>
    <span className="summary-caption">{description}</span>
  </article>;
}

export default function Overview({ data, asOf, onSelect, onAlert, notify }) {
  const [range, setRange] = useState(30);
  const [kind, setKind] = useState("latency");
  const [trend, setTrend] = useState(["error_rate", "timeout_rate"]);
  const rows = useMemo(() => recentWindows(data.windows, range, asOf), [data.windows, range, asOf]);
  const { total_events: total, totals, active_alerts: activeCount } = data.summary;
  const rate = total ? totals.DELIVERED / total * 100 : null;
  const cards = [
    ["Total events", total, "Across all sources", "stack", "blue"],
    ["Delivered", totals.DELIVERED, "Confirmed by the receiver", "circleCheck", "green"],
    ["Failed", totals.FAILED, "Terminal delivery outcomes", "alerts", "red"],
    ["Active alerts", activeCount, "Unusual metric windows", "pulse", "violet"],
  ];
  const series = kind === "latency" ? ["p95_latency_ms"] : trend;
  function toggleSeries(key) {
    setTrend(current => current.includes(key) ? current.length > 1 ? current.filter(item => item !== key) : current : [...current, key]);
  }
  return <>
    <div className="summary-grid">{cards.map(([label, value, description, icon, tone], index) =>
      <SummaryCard key={label} {...{ label, value, description, icon, tone, index }} />)}</div>
    <div className="operating-strip panel">
      <div><Icon name="trend" /><span>Delivery success rate</span><strong>{rate == null ? "—" : <Counter value={rate} decimals={1} suffix="%" />}</strong></div>
      <div><Icon name="clock" /><span>Pending &amp; processing</span><strong><Counter value={totals.PENDING + totals.IN_PROGRESS} /></strong></div>
      <div><Icon name="refresh" /><span>Scheduled retries</span><strong><Counter value={totals.RETRY_SCHEDULED} /></strong>
        {data.summary.demo_retry_stats?.totalRetries > 0 && (
          <small className="strip-sub">+{data.summary.demo_retry_stats.totalRetries} demo executed ({data.summary.demo_retry_stats.retriedEvents} events)</small>
        )}
      </div>
    </div>
    {data.summary.workers && <section className="panel circuit-panel" aria-label="Worker health">
      <SectionHead title="Delivery workers" description="Checked in during the last 20 seconds"
        actions={<strong className="circuit-state" data-state={!data.summary.workers.active ? "OPEN" :
          data.summary.workers.active < data.summary.workers.expected ? "HALF_OPEN" : "CLOSED"}>
          {data.summary.workers.active} active
        </strong>} />
      {data.summary.workers.warnings.length > 0 && <div role="status" className="worker-warnings">
        {data.summary.workers.warnings.map(message => <p key={message}>{message}</p>)}
      </div>}
    </section>}
    {data.circuits?.map(circuit => <CircuitCard key={circuit.destination_id} circuit={circuit} />)}
    <div className="overview-grid">
      <section className="panel chart-panel">
        <SectionHead title="Delivery performance" description={kind === "latency" ? "P95 delivery latency · milliseconds per closed window" : "Failed and timed-out attempts · percentage per closed window"}
          actions={<Range value={range} onChange={setRange} />} />
        <div className="chart-options">
          <div className="chart-tabs"><button aria-pressed={kind === "latency"} onClick={() => setKind("latency")}>P95 latency</button>
            <button aria-pressed={kind === "errors"} onClick={() => setKind("errors")}>Errors &amp; timeouts</button></div>
          <span className="chart-annotation"><i /> Anomaly window</span>
        </div>
        {kind === "errors" && <div className="series-picker">{["error_rate", "timeout_rate"].map(key =>
          <button type="button" key={key} aria-pressed={trend.includes(key)} onClick={() => toggleSeries(key)}>
            <i style={{ background: METRICS[key].color }} />{METRICS[key].label}</button>)}</div>}
        <TrendChart key={kind + range} rows={rows} series={series} label={kind === "latency" ? "P95 delivery latency in milliseconds" : "Error and timeout trend"} area height={207} />
      </section>
      <section className="panel distribution-panel">
        <SectionHead title="Event distribution" description="Status of accepted events" />
        <Distribution totals={totals} />
      </section>
      <section className="panel recent-events">
        <SectionHead title="Recent events" description="Latest activity across sources"
          actions={<a className="button subtle" href="#events">View events <Icon name="right" size={15} /></a>} />
        <EventsTable events={data.events.slice(0, 5)} compact onSelect={onSelect} notify={notify} />
      </section>
      <section className="panel recent-alerts">
        <SectionHead title="Recent anomalies" description="Latest stored anomaly decisions"
          actions={<a className="icon-button button subtle" href="#alerts" aria-label="View anomaly alerts"><Icon name="arrow" size={16} /></a>} />
        <div>{!data.alerts.length && <Empty title="No active alerts" message="New active anomalies will appear here." />}{data.alerts.map(alert => <AlertPreview key={alert.id} alert={alert} onSelect={onAlert} />)}</div>
      </section>
    </div>
  </>;
}
