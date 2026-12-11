import React, { useMemo, useState } from "react";
import { METRICS, STATUS } from "../data/mock.js";
import { Icon } from "../ui/Icons.jsx";
import { Distribution, TrendChart } from "../ui/Charts.jsx";
import { Counter, Range, SectionHead } from "../ui/Primitives.jsx";
import { EventsTable } from "./Events.jsx";
import { AlertPreview } from "./Alerts.jsx";

function SummaryCard({ label, value, description, icon, tone, suffix, decimals, index }) {
  return <article className="summary-card panel" data-cursor-card style={{ "--item": index, "--accent": "var(--" + tone + ")" }}>
    <div className="summary-label"><span className={"metric-icon " + tone}><Icon name={icon} size={18} /></span><span>{label}</span></div>
    <strong className="summary-number"><Counter value={value} suffix={suffix} decimals={decimals} /></strong>
    <span className="summary-caption">{description}</span>
  </article>;
}

export default function Overview({ data, onSelect, onAlert, notify }) {
  const [range, setRange] = useState(30);
  const [kind, setKind] = useState("latency");
  const [trend, setTrend] = useState(["error_rate", "timeout_rate"]);
  const rows = useMemo(() => data.windows.slice(-range), [data.windows, range]);
  const totals = useMemo(() => {
    const counts = Object.fromEntries(Object.keys(STATUS).map(key => [key, 0]));
    data.events.forEach(event => counts[event.status] += 1);
    return counts;
  }, [data.events]);
  const active = data.alerts.filter(alert => alert.active);
  const rate = data.events.length ? totals.DELIVERED / data.events.length * 100 : 0;
  const cards = [
    ["Total events", data.events.length, "Across all demo sources", "stack", "blue"],
    ["Delivered", totals.DELIVERED, "Confirmed by the receiver", "circleCheck", "green"],
    ["Failed", totals.FAILED, "Terminal delivery outcomes", "alerts", "red"],
    ["Active alerts", active.length, "Unusual metric windows", "pulse", "violet"],
  ];
  const series = kind === "latency" ? ["p95_latency_ms"] : trend;
  function toggleSeries(key) {
    setTrend(current => current.includes(key) ? current.length > 1 ? current.filter(item => item !== key) : current : [...current, key]);
  }
  return <>
    <div className="summary-grid">{cards.map(([label, value, description, icon, tone], index) =>
      <SummaryCard key={label} {...{ label, value, description, icon, tone, index }} />)}</div>
    <div className="operating-strip panel">
      <div><Icon name="trend" /><span>Delivery success rate</span><strong><Counter value={rate} decimals={1} suffix="%" /></strong></div>
      <div><Icon name="clock" /><span>Pending &amp; processing</span><strong><Counter value={totals.PENDING + totals.IN_PROGRESS} /></strong></div>
      <div><Icon name="refresh" /><span>Scheduled retries</span><strong><Counter value={totals.RETRY_SCHEDULED} /></strong></div>
    </div>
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
        <SectionHead title="Event distribution" description="Delivery status in the demo dataset" />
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
        <div>{active.slice(0, 3).map(alert => <AlertPreview key={alert.id} alert={alert} onSelect={onAlert} />)}</div>
      </section>
    </div>
  </>;
}
