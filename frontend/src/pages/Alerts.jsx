import React, { useState } from "react";
import { METRICS, MODEL } from "../data/monitoring.js";
import { Icon } from "../ui/Icons.jsx";
import { Timestamp, useTimezone } from "../ui/Timezone.jsx";
import { Badge, Copy, decimal, Dialog, Empty, percent, Pager, SectionHead, Skeleton, shortId } from "../ui/Primitives.jsx";

const featureValue = (key, value) => value == null ? "—" : METRICS[key].unit === "%" ? percent(value) :
  String(value) + (METRICS[key].unit ? " " + METRICS[key].unit : "");

export function AlertPreview({ alert, onSelect }) {
  return <button type="button" className="alert-preview" aria-label={"View details for alert " + alert.id} aria-haspopup="dialog" onClick={() => onSelect(alert)}>
    <span className={"alert-symbol " + (alert.active ? "red" : "neutral")}><Icon name="alerts" size={16} /></span>
    <span><strong>{alert.active ? "Anomalous metric window" : "Historical anomaly"}{alert.is_demo ? " · Demo" : ""}</strong><small><Timestamp value={alert.window_start} format="compactMinute" /> · Score {decimal(alert.score)}</small></span>
    <Icon name="right" size={15} />
  </button>;
}

export function ModelCard() {
  return <section className="panel model-card">
    <SectionHead title="Detection model" description="Phase 13A · Isolation Forest" actions={<span className="metric-icon green"><Icon name="shield" /></span>} />
    <dl className="model-list">
      <div><dt>Version</dt><dd className="mono break">{MODEL.version}</dd></div>
      <div><dt>Training windows</dt><dd className="mono">{MODEL.training.toLocaleString("en-US")}</dd></div>
      <div><dt>Isolation trees</dt><dd className="mono">{MODEL.trees}</dd></div>
      <div><dt>Samples per tree</dt><dd className="mono">{MODEL.samples}</dd></div>
      <div><dt>Input features</dt><dd className="mono">{MODEL.features}</dd></div>
      <div><dt>Threshold</dt><dd className="mono break" title={String(MODEL.threshold)}>{String(MODEL.threshold)}</dd></div>
    </dl>
    <div className="model-evaluation"><strong>Historical evaluation</strong><p>Synthetic held-out F1 <b>94.79%</b></p>
      <p>Local verification <b>7 / 7 windows</b></p><small>Small local sample. These scores describe completed experiments.</small></div>
  </section>;
}

export default function Alerts({ result, filters, setFilters, onSelect, error, refresh }) {
  const { zone } = useTimezone();
  const [search, setSearch] = useState("");
  const [version, setVersion] = useState(filters.model_version);
  const rows = (result?.items ?? []).filter(alert => !search ||
    [alert.id, alert.model_version, alert.window_start].some(value => value.toLowerCase().includes(search.trim().toLowerCase())));
  function change(values) {
    setFilters(previous => ({ ...previous, offset: 0, ...values }));
  }
  return <div className="alerts-layout">
    <section className="panel alerts-panel">
      <SectionHead title="Alert history" description="Stored decisions and their metric evidence" />
      <form className="filters" onSubmit={event => {
        event.preventDefault();
        change({ model_version: version.trim() });
      }}>
        <label className="searchbox"><Icon name="search" size={17} /><input aria-label="Search this alert page" value={search}
          onChange={event => setSearch(event.target.value)} placeholder="Search this page…" /></label>
        <select aria-label="Alert activity" value={filters.active} onChange={event => change({ active: event.target.value })}>
          <option value="">All alerts</option><option value="true">Active</option><option value="false">Inactive</option>
        </select>
        <label className="searchbox"><input aria-label="Alert model version" value={version} maxLength={128}
          onChange={event => setVersion(event.target.value)} placeholder="Exact model version" /></label>
        <button className="button" type="submit">Apply filters</button>
      </form>
      {result ? <>
      <div className="alert-list">{rows.map(alert => <button key={alert.id} type="button" className="alert-record" data-cursor-card
        aria-label={"View details for alert " + alert.id} aria-haspopup="dialog" onClick={() => onSelect(alert)}>
        <span className="alert-record-head"><span className={"alert-symbol " + (alert.active ? "red" : "neutral")}><Icon name="alerts" /></span>
          <span className="alert-record-summary"><strong>Anomalous metric window</strong>
            <small className="mono" title={alert.id}>{shortId(alert.id)} · <Timestamp value={alert.window_start} format="compactMinute" /></small></span>
          <span className="status-cell alert-badges">
            {alert.is_demo && <Badge tone="blue">Demo</Badge>}
            <Badge tone={alert.active ? "red" : "neutral"}>{alert.active ? "Active" : "Inactive"}</Badge>
          </span>
        </span>
        <span className="alert-values">
          <span className="alert-value"><span>Detected {zone}</span><strong><Timestamp value={alert.first_detected_at} format="compactMinute" showZone={false} /></strong></span>
          <span className="alert-value"><span>Decision score</span><strong>{decimal(alert.score)}</strong></span>
          <span className="alert-value"><span>Threshold</span><strong>{decimal(alert.threshold)}</strong></span>
          <span className="alert-value"><span>Model</span><strong title={alert.model_version}>{alert.model_version}</strong></span>
        </span>
        <span className="alert-view-details">View details <Icon name="right" size={14} /></span>
      </button>)}
      {!rows.length && <Empty title="No matching alerts" message="Try selecting another status or model version." />}</div>
        <Pager offset={filters.offset} count={result.items.length} hasMore={result.has_more} limit={filters.limit}
          onPage={offset => change({ offset })} onLimit={limit => change({ limit })} />
      </> : error ? <Empty title="Alerts unavailable" message={error}
        action={<button className="button" onClick={refresh}>Try again</button>} /> : <Skeleton showTitle={false} />}
    </section>
    <ModelCard />
  </div>;
}

function DecisionScale({ score, threshold }) {
  const [selected, setSelected] = useState("score");
  const isAnomaly = score <= threshold;
  const min = Math.min(score, threshold) - .04;
  const max = Math.max(score, threshold) + .04;
  const at = value => (value - min) / (max - min) * 100 + "%";
  const distance = Math.abs(score - threshold);

  return <section className="score-panel">
    <h3>Decision score vs. threshold</h3>
    <div className="score-values">
      <div><span>Decision score</span><strong className={"mono" + (isAnomaly ? " red-text" : "")}>{score}</strong></div>
      <div><span>Stored threshold</span><strong className="mono">{threshold}</strong></div>
    </div>
    <div className="threshold-track" role="group" aria-label="Inspect the decision score and threshold">
      <span className="threshold-zone" style={{ width: at(threshold) }} aria-hidden="true" />
      <button type="button" className="threshold-marker" style={{ left: at(threshold) }}
        aria-label="Inspect stored threshold" aria-pressed={selected === "threshold"}
        onFocus={() => setSelected("threshold")} onPointerEnter={() => setSelected("threshold")} onClick={() => setSelected("threshold")} />
      <button type="button" className="score-marker" style={{ left: at(score) }}
        aria-label="Inspect decision score" aria-pressed={selected === "score"}
        onFocus={() => setSelected("score")} onPointerEnter={() => setSelected("score")} onClick={() => setSelected("score")} />
    </div>
    <div className="score-legend"><span>More unusual</span>
      <Badge tone={isAnomaly ? "red" : "green"}>{isAnomaly ? "Anomaly" : "Normal"}</Badge>
      <span>Less unusual</span>
    </div>
    <p className="score-inspection" aria-live="polite">
      {selected === "threshold" ? "Stored threshold: " + threshold : "Decision score: " + score}
    </p>
    <p className="score-explanation">
      {isAnomaly ? "Isolation Forest flagged this window because its decision score was " +
        (distance === 0 ? "equal to" : distance.toPrecision(5) + " below") + " the stored threshold."
        : "The decision score was above the stored threshold, so this window was classified as normal."}
    </p>
  </section>;
}

export function AlertDetail({ alert, onClose, notify, onSelectEvent }) {
  return <Dialog title="Anomaly evidence" onClose={onClose}>
    <div className="details-body">
      {alert.is_demo && <p className="demo-detail-note" role="status">
        Session demonstration alert ({alert.scenario_title}) · Evaluated by Isolation Forest ({alert.model_version}) from archived verification evidence ({alert.demo_profile}).
      </p>}
      <div className="detail-title"><div><span className="muted">Metric window</span><h3><Timestamp value={alert.window_start} format="minute" showZone={false} />–<Timestamp value={alert.window_end} format="minute" /></h3></div>
        <span className="status-cell">{alert.is_demo && <Badge tone="blue">Session demo</Badge>}<Badge tone={alert.active ? "red" : "neutral"}>{alert.active ? "Active" : "Inactive"}</Badge></span></div>
      <dl className="detail-grid alert-detail-grid">
        <div className="wide"><dt>Alert ID</dt><dd className="mono break" data-alert-detail-id>{alert.id}<Copy value={alert.id} notify={notify} /></dd></div>
        <div className="wide"><dt>Model version</dt><dd className="mono break">{alert.model_version}</dd></div>
        <div><dt>Window start</dt><dd className="mono"><Timestamp value={alert.window_start} format="full" /></dd></div>
        <div><dt>Window end</dt><dd className="mono"><Timestamp value={alert.window_end} format="full" /></dd></div>
        <div><dt>Detected</dt><dd className="mono"><Timestamp value={alert.first_detected_at} format="full" /></dd></div>
        <div><dt>Last updated</dt><dd className="mono"><Timestamp value={alert.updated_at} format="full" /></dd></div>
        <div><dt>Scored</dt><dd className="mono"><Timestamp value={alert.scored_at} format="full" /></dd></div>
        <div><dt>Window revision</dt><dd className="mono">{alert.window_revision}</dd></div>
      </dl>
      <DecisionScale score={alert.score} threshold={alert.threshold} />
      <section className="evidence"><h3>Stored metric evidence</h3>
        {Object.entries(METRICS).map(([key, item]) => <div key={key}><i style={{ background: item.color }} /><span>{item.label}</span>
          <strong className="mono">{featureValue(key, alert.evidence[key])}</strong></div>)}
        {alert.destination && <p className="footnote break">Destination: <span className="mono">{alert.destination}</span></p>}
      </section>
      {alert.associated_events?.length > 0 && <section className="evidence"><h3>Associated execution evidence</h3>
        {alert.associated_events.map(item => <div key={item.id}>
          <span className="mono">{item.event_key} ({item.http_statuses.join(" → ")})</span>
          {onSelectEvent ? <button type="button" className="text-button mono" onClick={() => onSelectEvent(item.id)}>
            Inspect ({item.status})
          </button> : <strong className="mono">{item.status}</strong>}
        </div>)}
      </section>}
      <p className="footnote">The score reflects how unusual the observations were. Use the delivery history to investigate the cause.</p>
    </div>
  </Dialog>;
}
