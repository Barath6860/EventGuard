import React, { useEffect, useState } from "react";
import { Brand, Icon } from "./Icons.jsx";
import { NetworkBackdrop } from "./NetworkBackdrop.jsx";
import { Dialog, IconButton } from "./Primitives.jsx";

export const pages = {
  overview: { title: "Overview", icon: "overview" },
  events: { title: "Events", heading: "Delivery events", icon: "events", summary: "Explore event status, delivery history, and retry schedules." },
  metrics: { title: "Metrics", heading: "Receiver metrics", icon: "metrics", summary: "Explore the five observed features used for anomaly detection." },
  alerts: { title: "Anomaly Alerts", heading: "Anomaly alerts", icon: "alerts", summary: "Inspect unusual delivery windows and the evidence behind each alert." },
};

function Links({ page, onAction }) {
  const order = Object.entries(pages);
  const index = order.findIndex(([key]) => key === page);
  return <nav className="nav-links" aria-label="Monitoring pages" style={{ "--active-index": index }}>
    <div className="active-track" aria-hidden="true" />
    {order.map(([key, item]) => <a href={"#" + key} key={key} aria-label={item.title} aria-current={page === key ? "page" : undefined} onClick={onAction}>
      <Icon name={item.icon} size={18} /><span>{item.title}</span><span className="nav-tooltip" aria-hidden="true">{item.title}</span>
    </a>)}
  </nav>;
}

function SidebarContent({ page, onAction, collapsed, toggle, account }) {
  return <>
    <a className="brand-link" href="#overview" onClick={onAction} aria-label="EventGuard overview"><Brand /></a>
    <div className="side-nav"><span className="side-label">MONITORING</span><Links page={page} onAction={onAction} /></div>
    <div className="side-bottom">
      <span className="demo-indicator" title="Mock data"><i aria-hidden="true" /><span>Mock data</span></span>
      <div className="account-card" tabIndex={collapsed ? 0 : undefined}>
        <span className="account-icon"><Icon name="person" size={18} /></span>
        <div className="account-copy"><strong>Admin</strong><small>{account.display_name}</small></div>
      </div>
      {toggle && <button className="collapse-button" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        onClick={toggle} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}><Icon name="panel" size={17} /><span>Collapse sidebar</span></button>}
    </div>
  </>;
}

const utcDate = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", day: "2-digit", month: "short", year: "numeric",
});

function WorkspaceDate() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const interval = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(interval);
  }, []);
  return <time className="workspace-date" dateTime={now.toISOString().slice(0, 10)}>
    <Icon name="clock" size={14} /><span>{utcDate.format(now)} · UTC</span>
  </time>;
}

export function Shell({ page, justSignedIn, account, children, collapsed, toggleCollapse, mobile, setMobile, effects, toggleEffects, refresh, loading, onSignOut, signingOut }) {
  const info = pages[page];
  return <div className={"shell" + (collapsed ? " collapsed" : "") + (justSignedIn ? " signed-in" : "")}>
    <a className="skip-link" href="#main-content" onClick={event => {
      event.preventDefault();
      document.getElementById("main-content").focus();
    }}>Skip to content</a>
    <aside className="sidebar"><SidebarContent page={page} collapsed={collapsed} toggle={toggleCollapse} account={account} /></aside>
    {mobile && <Dialog title="Navigation" variant="mobile-nav" onClose={() => setMobile(false)}>
      <SidebarContent page={page} onAction={() => setMobile(false)} account={account} />
    </Dialog>}
    <div className="workspace">
      <NetworkBackdrop animated={effects} />
      <header className="topbar">
        <div className="top-left"><IconButton className="mobile-toggle" label="Open navigation" icon="menu" onClick={() => setMobile(true)} />
          <span className="crumb-root">Workspace</span><Icon name="right" size={13} /><strong>{info.title}</strong></div>
        <div className="top-actions">
          <WorkspaceDate />
          <IconButton icon="spark" label="Enhanced cursor effects" aria-pressed={effects} className={"effects-button" + (effects ? " selected" : "")} onClick={toggleEffects} />
          <button className="button refresh-button" aria-label="Refresh" disabled={loading} onClick={refresh}><Icon name="refresh" size={16} className={loading ? "spinning" : ""} /><span>Refresh</span></button>
          <IconButton icon="logout" label="Sign out" data-sign-out disabled={signingOut} onClick={onSignOut} />
        </div>
      </header>
      <main id="main-content" className="content" tabIndex={-1}>
        <div key={page} className="page">
          {page !== "overview" && <header className="page-head">
            <div><h1>{info.heading}</h1><p>{info.summary}</p></div>
          </header>}
          {children}
        </div>
      </main>
    </div>
  </div>;
}
