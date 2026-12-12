import React, { useMemo, useState } from "react";
import { METRICS, recentWindows } from "../data/monitoring.js";
import { TrendChart } from "../ui/Charts.jsx";
import { Timestamp, useTimezone } from "../ui/Timezone.jsx";
import { Badge, integer, percent, Range, SectionHead } from "../ui/Primitives.jsx";

export default function Metrics({ windows, asOf }) {
  const { zone } = useTimezone();
  const [range, setRange] = useState(60);
  const rows = useMemo(() => recentWindows(windows, range, asOf), [windows, range, asOf]);
  const latest = rows.findLast(row => !row.missing);
  const end = Date.parse(rows.at(-1).window_start) + 60_000;
  return <>
    <div className="panel metrics-banner"><div><strong>Receiver telemetry</strong><p>Closed 60-second windows · {zone}</p>
      <p><Timestamp value={rows[0].window_start} format="compactMinute" showZone={false} /> to{" "}
        <Timestamp value={end} format="compactMinute" /></p></div><Range value={range} onChange={setRange} /></div>
    <div className="metrics-grid">{Object.entries(METRICS).map(([key, meta]) => <section className={"panel chart-panel " + (key === "p95_latency_ms" ? "wide-chart" : "")} key={key}>
      <SectionHead title={meta.label} description={key === "p95_latency_ms" ? "95th percentile of observed delivery latency · ms" :
        meta.unit === "%" ? "Share of observed attempts · %" : "Completed observed deliveries per window"}
        actions={<span className="chart-latest mono" style={{ color: meta.color }}>{latest?.[key] == null ? "—" :
          meta.unit === "%" ? percent(latest[key]) : integer.format(latest[key]) + (meta.unit ? " " + meta.unit : "")}</span>} />
      <TrendChart key={range} rows={rows} series={[key]} label={meta.label} height={key === "p95_latency_ms" ? 220 : 176} area />
    </section>)}</div>
    <section className="panel telemetry-card"><SectionHead title="Window quality" description="Empty and sparse observations stay visible. Scoring requires five observed attempts." />
      <div className="quality-list">{rows.filter(row => !row.missing && !row.eligible).map(row => <div key={row.id}>
        <span className="mono"><Timestamp value={row.window_start} format="compactMinute" /></span>
        <Badge tone={row.attempt_count ? "amber" : "neutral"}>{row.attempt_count ? "Sparse" : "Empty"}</Badge>
        <span>{row.attempt_count} observed</span><span>P95 —</span></div>)}
        {rows.every(row => row.missing) ? <p>No stored windows in this range.</p> :
          rows.every(row => row.missing || row.eligible) && <p>No empty or sparse observations in the stored windows.</p>}
      </div>
    </section>
  </>;
}
