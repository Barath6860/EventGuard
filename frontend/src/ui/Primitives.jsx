import React, { useEffect, useId, useRef, useState } from "react";
import { Icon } from "./Icons.jsx";
import { STATUS } from "../data/mock.js";

export const integer = new Intl.NumberFormat("en-US");
export const utc = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});
export const dateUtc = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "2-digit", month: "short" });
export const clock = value => value ? utc.format(new Date(value)) : "—";
export const minute = value => clock(value).slice(0, 5);
export const decimal = value => value == null ? "—" : Number(value).toFixed(6);
export const percent = value => value == null ? "—" : (value * 100).toFixed(1) + "%";
export const shortId = value => value.slice(0, 4) + "…" + value.slice(-6);
export function statusInfo(status) {
  if (status === "STARTED") return STATUS.IN_PROGRESS;
  return STATUS[status] || (status === "ABANDONED" ? { label: "Abandoned", tone: "neutral" } : { label: status, tone: "neutral" });
}

export function Badge({ tone = "neutral", children }) {
  return <span className={"badge " + tone}><span />{children}</span>;
}

export function Status({ value }) {
  const info = statusInfo(value);
  return <Badge tone={info.tone}>{info.label}</Badge>;
}

export function IconButton({ icon, label, children, className = "", ...props }) {
  return <button className={"button icon-button " + className} type="button" title={label} aria-label={label} {...props}>
    <Icon name={icon} size={16} />{children}
  </button>;
}

export function Copy({ value, notify, label = "Copy value" }) {
  async function copy() {
    try { await navigator.clipboard.writeText(value); notify("Copied to clipboard.", "success"); }
    catch { notify("Clipboard is unavailable in this browser.", "error"); }
  }
  return <IconButton label={label} icon="copy" className="bare" onClick={copy} />;
}

export function SectionHead({ title, description, actions }) {
  return <div className="section-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{actions}</div>;
}

export function Empty({ title = "Nothing to show", message = "Try a different filter.", action }) {
  return <div className="empty"><Icon name="inbox" size={28} /><h3>{title}</h3><p>{message}</p>{action}</div>;
}

export function Skeleton({ showTitle = true }) {
  return <div className="skeleton-wrap" role="status" aria-label="Loading dashboard">
    {showTitle && <div className="skeleton skeleton-title" />}<div className="summary-grid">
      {[0, 1, 2, 3].map(key => <div className="skeleton" key={key} />)}
    </div><div className="skeleton skeleton-chart" />
  </div>;
}

export function Dialog({ title, children, onClose, variant = "drawer", dismissible = true, showClose = true }) {
  const ref = useRef(null);
  const callback = useRef(onClose);
  callback.current = onClose;
  const heading = useId();
  const [closing, setClosing] = useState(false);
  const closeTimer = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    const focus = document.activeElement;
    dialog.showModal();
    return () => {
      clearTimeout(closeTimer.current);
      dialog.close();
      if (focus instanceof HTMLElement && focus.isConnected) focus.focus({ preventScroll: true });
    };
  }, []);
  function dismiss() {
    if (closing || !dismissible) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { callback.current(); return; }
    setClosing(true);
    closeTimer.current = setTimeout(() => callback.current(), 150);
  }
  return <dialog ref={ref} aria-labelledby={heading} className={"dialog " + variant + (closing ? " closing" : "")}
    onCancel={event => { event.preventDefault(); dismiss(); }}
    onClick={event => { if (event.target === event.currentTarget) dismiss(); }}>
    <div className="dialog-inner">
      <header className="dialog-header"><h2 id={heading}>{title}</h2>{showClose && <IconButton label="Close" icon="close" onClick={dismiss} disabled={!dismissible || closing} autoFocus />}</header>
      {children}
    </div>
  </dialog>;
}

export function Range({ value, onChange }) {
  return <div className="segment" aria-label="Chart time range">{[15, 30, 60].map(range =>
    <button key={range} type="button" aria-pressed={value === range} onClick={() => onChange(range)}>{range}m</button>
  )}</div>;
}

export function Pager({ offset, limit, total, onPage, onLimit }) {
  return <div className="pager"><span>{total ? integer.format(offset + 1) + "–" + integer.format(Math.min(offset + limit, total)) : "0"} of {integer.format(total)} records</span>
    <div><label className="page-limit">Rows <select aria-label="Rows per page" value={limit} onChange={event => onLimit(Number(event.target.value))}>
      {[10, 25, 50].map(size => <option key={size}>{size}</option>)}</select></label>
      <IconButton icon="left" label="Previous page" disabled={offset === 0} onClick={() => onPage(offset - limit)} />
      <IconButton icon="right" label="Next page" disabled={offset + limit >= total} onClick={() => onPage(offset + limit)} />
    </div></div>;
}

export function Toasts({ items, remove }) {
  return <div className="toasts" aria-live="polite" aria-relevant="additions">{items.map(item => <div className={"toast " + item.tone} key={item.id}>
    <Icon name={item.tone === "success" ? "circleCheck" : item.tone === "error" || item.tone === "warning" ? "alerts" : "pulse"} />
    <span>{item.message}</span><IconButton icon="close" label="Dismiss notification" className="bare" onClick={() => remove(item.id)} />
  </div>)}</div>;
}

export function Counter({ value, decimals = 0, suffix = "" }) {
  const [shown, setShown] = useState(value);
  const shownRef = useRef(value);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      shownRef.current = value; setShown(value); return undefined;
    }
    const started = performance.now();
    const initial = shownRef.current === value ? value * .93 : shownRef.current;
    let frame;
    function animate(now) {
      const progress = Math.min((now - started) / 270, 1);
      shownRef.current = initial + (value - initial) * (1 - (1 - progress) ** 3);
      setShown(shownRef.current);
      if (progress < 1) frame = requestAnimationFrame(animate);
    }
    frame = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  const text = new Intl.NumberFormat("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return <span aria-label={text.format(value) + suffix}>{text.format(shown)}{suffix}</span>;
}
