import React, { useEffect, useId, useRef, useState } from "react";
import { METRICS, STATUS } from "../data/monitoring.js";
import { scaleMax, segments } from "../data/chart.js";
import { formatTimestamp } from "../data/timezone.js";
import { Timestamp, useTimezone } from "./Timezone.jsx";
import { decimal, integer, percent } from "./Primitives.jsx";

const fmt = (key, value) => value == null ? "—" : METRICS[key].unit === "%" ? percent(value) :
  integer.format(value) + (METRICS[key].unit ? " " + METRICS[key].unit : "");

export function TrendChart({ rows, series, label, height = 224, area = false }) {
  const { zone } = useTimezone();
  const [selected, setSelected] = useState(null);
  const [width, setWidth] = useState(620);
  const host = useRef(null);
  const uid = useId().replace(/[^a-z0-9-]/gi, "");
  useEffect(() => {
    const node = host.current;
    const observer = new ResizeObserver(entries => setWidth(Math.max(220, Math.floor(entries[0].contentRect.width))));
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const left = 49, right = 13, top = 14, bottom = height - 27;
  const plotWidth = width - left - right;
  const max = scaleMax(rows, series);
  const x = index => left + plotWidth * index / Math.max(rows.length - 1, 1);
  const y = value => bottom - (bottom - top) * value / max;
  const tickCount = width < 370 ? 4 : 6;
  const ticks = Array.from({ length: tickCount }, (_, i) => Math.round(i * (rows.length - 1) / (tickCount - 1)));
  function move(event) {
    const local = event.clientX - event.currentTarget.getBoundingClientRect().left;
    setSelected(Math.max(0, Math.min(rows.length - 1, Math.round((local - left) / plotWidth * (rows.length - 1)))));
  }
  function navigate(event) {
    if (!["ArrowLeft", "ArrowRight", "Escape"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Escape") setSelected(null);
    else setSelected(index => Math.max(0, Math.min(rows.length - 1, (index ?? 0) + (event.key === "ArrowRight" ? 1 : -1))));
  }
  const focus = selected === null ? null : rows[selected];
  return <div ref={host} className="chart-wrap" style={{ height }} data-native-cursor>
    <svg width="100%" height={height} viewBox={"0 0 " + width + " " + height}
      role="img" aria-label={label + ". Time shown in " + zone + ". Use arrow keys to inspect time windows."} tabIndex={0}
      onPointerMove={move} onPointerLeave={() => setSelected(null)} onKeyDown={navigate}
      onFocus={() => setSelected(index => index ?? rows.length - 1)} onBlur={() => setSelected(null)}>
      <defs>{series.map(key => <linearGradient key={key} id={uid + key} x2="0" y2="1">
        <stop offset="0%" stopColor={METRICS[key].color} stopOpacity=".24" />
        <stop offset="100%" stopColor={METRICS[key].color} stopOpacity=".015" />
      </linearGradient>)}</defs>
      {[0, 1, 2, 3, 4].map(i => {
        const value = max * i / 4;
        return <g key={i}><line className="chart-grid" x1={left} x2={width - right} y1={y(value)} y2={y(value)} />
          <text x={left - 9} y={y(value) + 4} textAnchor="end">{METRICS[series[0]].unit === "%" ? Math.round(value * 100) + "%" : Math.round(value)}</text></g>;
      })}
      {ticks.map((index, i) => <text key={i} x={x(index)} y={height - 5} data-window-start={rows[index]?.window_start} textAnchor={i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"}>
        {rows[index] && formatTimestamp(rows[index].window_start, zone, "minute", false)}
      </text>)}
      {series.flatMap(key => segments(rows, key).map((part, i) => {
        if (part.length === 1) {
          const [[index, value]] = part;
          return <circle key={key + i} cx={x(index)} cy={y(value)} r="3" fill={METRICS[key].color} />;
        }
        const line = part.map(([index, value], j) => (j ? "L" : "M") + x(index) + " " + y(value)).join(" ");
        const first = x(part[0][0]), last = x(part.at(-1)[0]);
        return <g key={key + i}>
          {area && <path className="chart-fill" fill={"url(#" + uid + key + ")"} d={line + " L" + last + " " + bottom + " L" + first + " " + bottom + " Z"} />}
          <path className="chart-line" d={line} fill="none" stroke={METRICS[key].color} strokeWidth="2" pathLength="1" />
        </g>;
      }))}
      {rows.map((row, index) => row.anomaly_score?.is_anomaly && row[series[0]] != null &&
        <circle key={row.id} cx={x(index)} cy={y(row[series[0]])} r="4" fill="#171720" stroke="#fa788e" strokeWidth="1.6" />)}
      {focus && <g><line className="chart-crosshair" x1={x(selected)} x2={x(selected)} y1={top} y2={bottom} />
        {series.map(key => focus[key] != null && <circle key={key} cx={x(selected)} cy={y(focus[key])} r="4.5" fill={METRICS[key].color} stroke="#101622" strokeWidth="2" />)}
      </g>}
    </svg>
    {!focus && rows.every(row => row.missing) && <p className="chart-empty">No stored windows in this range</p>}
    {focus && <div className="chart-tooltip" role="status" style={{ left: Math.max(4, Math.min(width - 184, x(selected) + 10)) }}>
      <strong><Timestamp value={focus.window_start} format="compactMinute" /></strong>
      {focus.window_end && <small>Ends <Timestamp value={focus.window_end} format="compactMinute" /></small>}
      {series.map(key => <div key={key}><span>{METRICS[key].label}</span><b>{fmt(key, focus[key])}</b></div>)}
      {focus.missing ? <small>No stored window</small> :
        !focus.eligible ? <small>{focus.attempt_count ? "Sparse window" : "Empty window"} · unscored</small> :
        !focus.anomaly_score && <small>Eligible · score unavailable</small>}
      {focus.anomaly_score && <small className={focus.anomaly_score.is_anomaly ? "red-text" : undefined}>
        {focus.anomaly_score.is_anomaly ? "Anomaly" : "Normal"} · score {decimal(focus.anomaly_score.score)}<br />
        Threshold {decimal(focus.anomaly_score.threshold)}<br />
        Scored <Timestamp value={focus.anomaly_score.scored_at} format="compact" /></small>}
    </div>}
  </div>;
}

export function Distribution({ totals }) {
  const total = Object.values(totals).reduce((sum, value) => sum + value, 0);
  const colors = { DELIVERED: "#54dca7", FAILED: "#f27e8e", RETRY_SCHEDULED: "#f5bb67", PENDING: "#63748e", IN_PROGRESS: "#58a4ff" };
  let offset = 0;
  return <div className="distribution"><div className="donut">
    <svg viewBox="0 0 172 172" aria-label="Event status distribution" role="img">
      <circle cx="86" cy="86" r="70" stroke="#252e3c" strokeWidth="13" fill="none" />
      {Object.entries(totals).map(([key, value]) => {
        const length = total ? value / total * 100 : 0;
        const start = offset;
        offset += length;
        return length > 0 && <circle key={key} cx="86" cy="86" r="70" pathLength="100" fill="none"
          stroke={colors[key]} strokeWidth="13" strokeDasharray={Math.max(.25, length - .65) + " 100"} strokeDashoffset={-start}
          transform="rotate(-90 86 86)"><title>{STATUS[key].label + " " + value}</title></circle>;
      })}
    </svg><div><strong>{integer.format(total)}</strong><span>Total events</span></div>
  </div><div className="distribution-key">{Object.entries(totals).map(([key, value]) =>
    <div key={key}><i style={{ background: colors[key] }} /><span>{STATUS[key].label}</span><strong>{integer.format(value)}</strong></div>
  )}</div></div>;
}
