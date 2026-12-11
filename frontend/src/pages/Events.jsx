import React, { useId, useMemo, useState } from "react";
import { STATUS, filterEvents, pageItems, retryReason } from "../data/mock.js";
import { Icon } from "../ui/Icons.jsx";
import {
  Badge,
  clock,
  Copy,
  dateUtc,
  Dialog,
  Empty,
  Pager,
  shortId,
  Status,
} from "../ui/Primitives.jsx";

export function EventsTable({ events, onSelect, notify, compact = false }) {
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
            <th>Attempts</th>
            <th>
              Created <span>UTC</span>
            </th>
            {!compact && (
              <th>
                Next retry <span>UTC</span>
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
                <Status value={event.status} />
              </td>
              <td className="mono">{event.attempt_count}</td>
              <td className="mono" title={event.created_at}>
                {compact
                  ? clock(event.created_at)
                  : dateUtc.format(new Date(event.created_at)) +
                    " · " +
                    clock(event.created_at)}
              </td>
              {!compact && (
                <td className="mono">{clock(event.next_attempt_at)}</td>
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

const initial = { search: "", status: "", source: "", event_type: "" };

export default function Events({ events, notify, onSelect }) {
  const [filters, setFilters] = useState(initial);
  const [offset, setOffset] = useState(0);
  const [limit, setLimit] = useState(10);
  const filtered = useMemo(
    () => filterEvents(events, filters),
    [events, filters],
  );
  const visibleOffset = Math.min(
    offset,
    Math.max(0, Math.ceil(filtered.length / limit) - 1) * limit,
  );
  const page = pageItems(filtered, visibleOffset, limit);
  const options = (key) =>
    [...new Set(events.map((event) => event[key]))].sort();
  function change(key, value) {
    setFilters((previous) => ({ ...previous, [key]: value }));
    setOffset(0);
  }
  return (
    <section className="panel event-panel">
      <div className="filters">
        <label className="searchbox">
          <Icon name="search" size={17} />
          <input
            value={filters.search}
            placeholder="Search events…"
            aria-label="Search events"
            onChange={(event) => change("search", event.target.value)}
          />
        </label>
        <select
          aria-label="Status filter"
          value={filters.status}
          onChange={(event) => change("status", event.target.value)}
        >
          <option value="">All statuses</option>
          {Object.entries(STATUS).map(([key, item]) => (
            <option key={key} value={key}>
              {item.label}
            </option>
          ))}
        </select>
        <select
          aria-label="Source filter"
          value={filters.source}
          onChange={(event) => change("source", event.target.value)}
        >
          <option value="">All sources</option>
          {options("source").map((value) => (
            <option key={value}>{value}</option>
          ))}
        </select>
        <select
          aria-label="Event type filter"
          value={filters.event_type}
          onChange={(event) => change("event_type", event.target.value)}
        >
          <option value="">All event types</option>
          {options("event_type").map((value) => (
            <option key={value}>{value}</option>
          ))}
        </select>
        <button
          className="button reset"
          type="button"
          onClick={() => {
            setFilters(initial);
            setOffset(0);
          }}
        >
          Reset
        </button>
      </div>
      <EventsTable events={page.items} onSelect={onSelect} notify={notify} />
      <Pager
        offset={visibleOffset}
        total={filtered.length}
        limit={limit}
        onPage={setOffset}
        onLimit={(value) => {
          setLimit(value);
          setOffset(0);
        }}
      />
    </section>
  );
}

export function EventDetail({ event, onClose, onRetry, notify }) {
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const reason = retryReason(event);
  const retryReasonId = useId();
  async function submit() {
    if (busy) return;
    setBusy(true);
    try {
      await onRetry(event.id, confirm.expected_attempt_count);
      setFeedback({
        tone: "success",
        message: "Mock retry scheduled. No delivery request was sent.",
      });
      notify("Mock retry scheduled.", "success");
      setConfirm(null);
    } catch (error) {
      setFeedback({ tone: "error", message: error.message });
      notify(error.message, "error");
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Dialog title="Event details" onClose={onClose}>
        <div className="details-body">
          <div className="detail-title">
            <div>
              <span className="muted">{event.event_type}</span>
              <h3 className="mono">{event.event_key}</h3>
            </div>
            <Status value={event.status} />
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
              <dd>{event.source}</dd>
            </div>
            <div>
              <dt>Created UTC</dt>
              <dd className="mono">
                {dateUtc.format(new Date(event.created_at))} ·{" "}
                {clock(event.created_at)}
              </dd>
            </div>
            <div>
              <dt>Next retry UTC</dt>
              <dd className="mono">{clock(event.next_attempt_at)}</dd>
            </div>
            <div>
              <dt>Retry after UTC</dt>
              <dd className="mono">{clock(event.retry_not_before)}</dd>
            </div>
          </dl>
          <section className="retry-box">
            <div>
              <strong>Manual retry</strong>
              <p>
                {2 - event.manual_retry_count} of 2 manual slots available ·
                Mock action
              </p>
            </div>
            <button
              className={"button retry-action" + (reason ? "" : " primary")}
              type="button"
              disabled={Boolean(reason)}
              aria-describedby={reason ? retryReasonId : undefined}
              title={reason || "Reserve a mock retry"}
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
          </section>
          <div className="timeline-head">
            <h3>Delivery timeline</h3>
            <span>{event.attempt_count} attempts</span>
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
                    <p className="mono">
                      {clock(attempt.started_at)} → {clock(attempt.finished_at)}{" "}
                      UTC
                    </p>
                    {attempt.error_type && (
                      <p>{attempt.error_type.replaceAll("_", " ")}</p>
                    )}
                    {attempt.scheduled_at && (
                      <p>
                        Scheduled{" "}
                        <span className="mono">
                          {clock(attempt.scheduled_at)} UTC
                        </span>
                      </p>
                    )}
                    {attempt.next_attempt_at && (
                      <p>
                        <Icon name="clock" size={13} /> Backoff until{" "}
                        <span className="mono">
                          {clock(attempt.next_attempt_at)} UTC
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
          {event.mock_payload && (
            <details className="payload">
              <summary>Mock payload</summary>
              <div>
                <Copy
                  value={JSON.stringify(event.mock_payload, null, 2)}
                  notify={notify}
                />
                <pre data-native-cursor>
                  {JSON.stringify(event.mock_payload, null, 2)}
                </pre>
              </div>
            </details>
          )}
        </div>
      </Dialog>
      {confirm && (
        <Dialog
          title="Schedule a mock retry?"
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
              <strong className="mono">{event.event_key}</strong> in the demo.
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
                {busy ? "Scheduling…" : "Confirm mock retry"}
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
