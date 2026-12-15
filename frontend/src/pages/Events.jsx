import React, { useEffect, useId, useState } from "react";
import { STATUS, retryReason } from "../data/monitoring.js";
import { receiverDestination } from "../data/api.js";
import { deriveFailureReason } from "../data/demo-session.js";
import { Icon } from "../ui/Icons.jsx";
import { Timestamp, useTimezone } from "../ui/Timezone.jsx";
import {
  Badge,
  Copy,
  Dialog,
  Empty,
  Pager,
  Skeleton,
  shortId,
  Status,
} from "../ui/Primitives.jsx";

function RetryTiming({ event }) {
  const scheduled = event.status === "RETRY_SCHEDULED" && event.next_attempt_at;
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!scheduled) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [scheduled]);

  if (event.status === "IN_PROGRESS") {
    return <span className="delivery-state"><i className="delivery-pulse" aria-hidden="true" />
      {event.attempt_count ? "Processing attempt " + event.attempt_count : "Processing"}</span>;
  }
  if (!scheduled) return <Timestamp value={event.next_attempt_at} format="compact" />;
  const seconds = Math.max(0, Math.ceil((Date.parse(scheduled) - now) / 1000));
  return <span className="retry-clock"><Timestamp value={scheduled} format="compact" />
    <small className="delivery-state"><i className="delivery-pulse" aria-hidden="true" />
      {seconds > 0 ? "Retry in " + seconds + "s" : "Awaiting worker pickup"}</small></span>;
}

export function EventsTable({ events, onSelect, notify, compact = false }) {
  const { zone } = useTimezone();
  function selectRow(click, id) {
    if (click.target.closest("button")) return;
    const selection = window.getSelection();
    if (
      selection &&
      !selection.isCollapsed &&
      click.currentTarget.contains(selection.anchorNode)
    )
      return;
    click.currentTarget
      .querySelector(".event-link")
      .focus({ preventScroll: true });
    onSelect(id);
  }
  if (!events.length)
    return (
      <Empty
        title="No matching events"
        message="Change the search or reset your filters to see more events."
      />
    );
  return (
    <div
      className="table-scroll"
      tabIndex={0}
      aria-label="Scrollable events table"
    >
      <table className={compact ? "compact-table" : ""}>
        <thead>
          <tr>
            <th>Event key</th>
            {!compact && <th>Event ID</th>}
            <th>Source</th>
            {!compact && <th>Event type</th>}
            <th>Status</th>
            {!compact && <th>HTTP</th>}
            <th>Attempts</th>
            <th>
              Created <span>{zone}</span>
            </th>
            {!compact && (
              <th>
                Next retry <span>{zone}</span>
              </th>
            )}
            <th>
              <span className="sr-only">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr
              key={event.id}
              className="event-row"
              onClick={(click) => selectRow(click, event.id)}
            >
              <td>
                <button
                  type="button"
                  className="text-button event-link mono"
                  aria-haspopup="dialog"
                  onClick={() => onSelect(event.id)}
                >
                  {event.event_key}
                </button>
              </td>
              {!compact && (
                <td>
                  <div className="id-cell mono" title={event.id}>
                    {shortId(event.id)}
                    <Copy
                      value={event.id}
                      notify={notify}
                      label="Copy event ID"
                    />
                  </div>
                </td>
              )}
              <td>
                <span className="source-name">{event.source}</span>
              </td>
              {!compact && <td>{event.event_type}</td>}
              <td>
                <span className="status-cell">
                  <Status value={event.status} />
                  {event.is_demo && <Badge tone="blue">Demo</Badge>}
                </span>
              </td>
              {!compact && (
                <td className="mono">{(() => {
                  const last = event.attempts?.at(-1);
                  if (!last) return "—";
                  return last.http_status != null ? "HTTP " + last.http_status : (last.error_type || last.outcome);
                })()}</td>
              )}
              <td className="mono">{event.attempt_count}</td>
              <td className="mono">
                <Timestamp value={event.created_at} format={compact ? "clock" : "compact"} showZone={false} />
              </td>
              {!compact && (
                <td className="mono"><RetryTiming event={event} /></td>
              )}
              <td>
                <span className="event-row-arrow" aria-hidden="true">
                  <Icon name="right" size={16} />
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Events({ result, filters, setFilters, initial, notify, onSelect, error, refresh }) {
  const [search, setSearch] = useState("");
  const [source, setSource] = useState(filters.source);
  const [eventType, setEventType] = useState(filters.event_type);
  const term = search.trim().toLowerCase();
  const shown = (result?.items ?? []).filter(event => !term ||
    [event.event_key, event.id, event.source, event.event_type].some(value => value.toLowerCase().includes(term)));
  function change(values) {
    setFilters(previous => ({ ...previous, offset: 0, ...values }));
  }
  return <section className="panel event-panel">
    <form className="filters" onSubmit={event => {
      event.preventDefault();
      change({ source: source.trim(), event_type: eventType.trim() });
    }}>
      <label className="searchbox"><Icon name="search" size={17} />
        <input value={search} onChange={event => setSearch(event.target.value)}
          placeholder="Search this page…" aria-label="Search this event page" /></label>
      <select aria-label="Status filter" value={filters.status} onChange={event => change({ status: event.target.value })}>
        <option value="">All statuses</option>
        {Object.entries(STATUS).map(([key, item]) => <option key={key} value={key}>{item.label}</option>)}
      </select>
      <label className="searchbox"><input aria-label="Source filter" placeholder="Exact source" value={source}
        maxLength={128} onChange={event => setSource(event.target.value)} /></label>
      <label className="searchbox"><input aria-label="Event type filter" placeholder="Exact event type" value={eventType}
        maxLength={128} onChange={event => setEventType(event.target.value)} /></label>
      <button className="button" type="submit">Apply filters</button>
      <button className="button reset" type="button" onClick={() => {
        setSource(""); setEventType(""); setSearch(""); setFilters(initial);
      }}>Reset</button>
    </form>
    {result ? <>
      <EventsTable events={shown} onSelect={onSelect} notify={notify} />
      <Pager offset={filters.offset} count={result.items.length} hasMore={result.has_more} limit={filters.limit}
        onPage={offset => change({ offset })} onLimit={limit => change({ limit })} />
    </> : error ? <Empty title="Events unavailable" message={error}
      action={<button className="button" onClick={refresh}>Try again</button>} /> : <Skeleton showTitle={false} />}
  </section>;
}

export function EventDetail({ event, error, onClose, onRetry, notify, readOnly = false }) {
  const { zone } = useTimezone();
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const reason = retryReason(event);
  const retryReasonId = useId();
  const lastAttempt = event.attempts?.at(-1);
  const failureReason = event.failure_reason || deriveFailureReason(event);
  async function submit() {
    if (busy) return;
    setBusy(true);
    try {
      await onRetry(event.id, confirm.expected_attempt_count);
      setFeedback({
        tone: "success",
        message: "Manual retry accepted by EventGuard.",
      });
      notify("Retry accepted and scheduled.", "success");
      setConfirm(null);
    } catch (error) {
      const message = error.status === 409 ? "The event changed or is currently ineligible. " + error.message : error.message;
      setFeedback({ tone: "error", message });
      if (error.status !== 401) notify(message, "error");
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Dialog title="Event details" onClose={onClose}>
        <div className="details-body">
          {error && <p className="data-freshness stale" role="status">Stale event details. {error}</p>}
          {event.is_demo && <p className="demo-detail-note" role="status">
            Session demonstration event ({event.scenario_title}) · Derived from archived verification evidence ({event.demo_profile}). Isolated to this browser session; not persisted to PostgreSQL.
          </p>}
          <div className="detail-title">
            <div>
              <span className="muted">{event.event_type}</span>
              <h3 className="mono">{event.event_key}</h3>
            </div>
            <span className="status-cell">
              {event.is_demo && <Badge tone="blue">Session demo</Badge>}
              <Status value={event.status} />
            </span>
          </div>
          <dl className="detail-grid">
            <div className="wide">
              <dt>Event ID</dt>
              <dd className="mono break">
                {event.id}
                <Copy value={event.id} notify={notify} label="Copy event ID" />
              </dd>
            </div>
            <div>
              <dt>Source</dt>
              <dd className="break">{event.source}</dd>
            </div>
            <div>
              <dt>Destination</dt>
              <dd className="mono break">{event.destination || event.destination_id || receiverDestination}</dd>
            </div>
            <div>
              <dt>Created {zone}</dt>
              <dd className="mono"><Timestamp value={event.created_at} format="compact" showZone={false} /></dd>
            </div>
            <div>
              <dt>Latest HTTP / latency</dt>
              <dd className="mono">{lastAttempt
                ? (lastAttempt.http_status != null ? "HTTP " + lastAttempt.http_status : (lastAttempt.error_type || lastAttempt.outcome)) +
                  (lastAttempt.duration_ms != null ? " · " + lastAttempt.duration_ms + " ms" : "")
                : "—"}</dd>
            </div>
            {failureReason && <div className="wide">
              <dt>Failure reason</dt>
              <dd className="red-text">{failureReason}</dd>
            </div>}
            <div>
              <dt>Next retry {zone}</dt>
              <dd className="mono"><RetryTiming event={event} /></dd>
            </div>
            <div>
              <dt>Delivery wait</dt>
              <dd>{({
                retry_after: "Waiting for Retry-After",
                backoff: "Waiting for retry backoff",
                circuit: "Waiting for the destination circuit",
                pickup: "Waiting for worker pickup",
              })[event.wait_reason] || "—"}</dd>
            </div>
            <div>
              <dt>Retry after {zone}</dt>
              <dd className="mono"><Timestamp value={event.retry_not_before} format="compact" showZone={false} /></dd>
            </div>
            <div><dt>Automatic attempts</dt><dd>{event.attempts.filter(attempt => !attempt.is_manual).length}</dd></div>
            <div><dt>Manual attempts</dt><dd>{event.attempts.filter(attempt => attempt.is_manual).length}</dd></div>
          </dl>
          {event.is_demo && <section className="evidence"><h3>Technical evidence</h3>
            <div><span>Scenario</span><strong className="mono">{event.scenario_id}</strong></div>
            <div><span>Order ID</span><strong className="mono">{event.order_id || "—"}</strong></div>
            <div><span>Idempotency key</span><strong className="mono">{event.idempotency_key || "—"}</strong></div>
            <div><span>Confirmed orders / receipts</span><strong className="mono">{(event.confirmed_orders ?? 0) + " / " + (event.receipt ? 1 : 0)}</strong></div>
            {event.receipt?.processed_at && <div><span>Receipt committed</span><strong className="mono"><Timestamp value={event.receipt.processed_at} format="compact" /></strong></div>}
          </section>}
          {!readOnly && <section className="retry-box">
            <div>
              <strong>Manual retry</strong>
              <p>
                {2 - event.manual_retry_count} of 2 manual slots available
              </p>
            </div>
            <button
              className={"button retry-action" + (reason ? "" : " primary")}
              type="button"
              disabled={Boolean(reason)}
              aria-describedby={reason ? retryReasonId : undefined}
              title={reason || "Schedule a manual retry"}
              onClick={() =>
                setConfirm({ expected_attempt_count: event.attempt_count })
              }
            >
              <Icon name="refresh" size={16} /> Retry event
            </button>
            {reason && (
              <p className="retry-reason" id={retryReasonId}>
                {reason}
              </p>
            )}
            {feedback && (
              <p
                className={"retry-reason feedback-" + feedback.tone}
                role="status"
              >
                {feedback.message}
              </p>
            )}
          </section>}
          <div className="timeline-head">
            <h3>Delivery timeline</h3>
            <span>{event.attempt_count} {event.attempt_count === 1 ? "attempt" : "attempts"}</span>
          </div>
          {event.attempts.length ? (
            <ol className="timeline">
              {event.attempts.map((attempt) => (
                <li key={attempt.attempt_no}>
                  <div className="timeline-node" data-outcome={attempt.outcome}>
                    <Icon
                      name={
                        attempt.outcome === "DELIVERED"
                          ? "check"
                          : attempt.outcome === "FAILED"
                            ? "close"
                            : "clock"
                      }
                      size={14}
                    />
                  </div>
                  <div className="timeline-card">
                    <div className="timeline-title">
                      <strong>Attempt {attempt.attempt_no}</strong>
                      <span className="mono">
                        {attempt.http_status ?? "—"} ·{" "}
                        {attempt.duration_ms == null
                          ? "—"
                          : attempt.duration_ms + " ms"}
                      </span>
                    </div>
                    <div className="timeline-meta">
                      <Status value={attempt.outcome} />
                      <Badge>
                        {attempt.is_manual ? "Manual" : "Automatic"}
                      </Badge>
                    </div>
                    {attempt.is_circuit_probe && <p className="mono">Circuit recovery probe</p>}
                    <p className="mono">Started <Timestamp value={attempt.started_at} /></p>
                    <p className="mono">Completed <Timestamp value={attempt.finished_at} /></p>
                    {attempt.error_type && (
                      <p>{attempt.error_type.replaceAll("_", " ")}</p>
                    )}
                    {attempt.scheduled_at && (
                      <p>
                        Scheduled{" "}
                        <span className="mono">
                          <Timestamp value={attempt.scheduled_at} />
                        </span>
                      </p>
                    )}
                    {attempt.next_attempt_at && (
                      <p>
                        <Icon name="clock" size={13} /> Backoff until{" "}
                        <span className="mono">
                          <Timestamp value={attempt.next_attempt_at} />
                        </span>
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <Empty
              title="No delivery attempts yet"
              message="The worker has not claimed this event."
            />
          )}
        </div>
      </Dialog>
      {confirm && (
        <Dialog
          title="Schedule a manual retry?"
          variant="modal"
          dismissible={!busy}
          onClose={() => setConfirm(null)}
        >
          <div className="confirmation">
            <span className="confirmation-icon">
              <Icon name="refresh" size={25} />
            </span>
            <p>
              This reserves one manual slot for{" "}
              <strong className="mono">{event.event_key}</strong>.
            </p>
            <div className="confirm-info">
              <span>Expected attempt count</span>
              <strong className="mono">{confirm.expected_attempt_count}</strong>
            </div>
            <div className="confirm-actions">
              <button
                className="button"
                disabled={busy}
                onClick={() => setConfirm(null)}
              >
                Cancel
              </button>
              <button
                className="button primary"
                disabled={busy}
                onClick={submit}
              >
                <Icon
                  name="refresh"
                  size={16}
                  className={busy ? "spinning" : ""}
                />
                {busy ? "Scheduling…" : "Confirm retry"}
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
