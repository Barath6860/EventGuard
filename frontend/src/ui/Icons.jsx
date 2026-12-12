import React from "react";

const paths = {
  flask: "M9 3h6 M10 3v7l-5 9a1.4 1.4 0 0 0 1.2 2h11.6a1.4 1.4 0 0 0 1.2-2l-5-9V3 M8 15h8",
  eye: "M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6z M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6z",
  eyeOff: "m3 3 18 18 M10 6.2a11 11 0 0 1 12 5.8s-1.8 3-4.7 4.7M14 17.7A11 11 0 0 1 2 12s1.8-3 4.7-4.7",
  logout: "M10 3H4v18h6 M10 12h10m-4-4 4 4-4 4",
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  events: "M3 7h18v13H3z M6 7V4h12v3 M9 12h6",
  metrics: "M3 3v18h18 M6 15l4-5 4 3 5-7",
  alerts: "M12 9v4m0 3h.01 M10.3 4.5l-8 14A1.6 1.6 0 0 0 3.7 21h16.6a1.6 1.6 0 0 0 1.4-2.5l-8-14a2 2 0 0 0-3.4 0z",
  stack: "M12 3l9 5-9 5-9-5 9-5z M3 12l9 5 9-5 M3 16l9 5 9-5",
  arrow: "M7 17 17 7 M7 7h10v10",
  right: "m9 6 6 6-6 6", left: "m15 6-6 6 6 6", down: "m6 9 6 6 6-6",
  check: "m5 12 4 4L19 6",
  circleCheck: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z m-14 0 3 3 5-6",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0z M12 6v6l4 2",
  refresh: "M21 4v6h-6 M3 20v-6h6 M4.5 8a8 8 0 0 1 13.5-3L21 10 M3 14l3 5a8 8 0 0 0 13.5-3",
  spark: "M12 2l1.7 5.3L19 9l-5.3 1.7L12 16l-1.7-5.3L5 9l5.3-1.7L12 2z M5 14v6 M2 17h6 M20 14v6 M17 17h6",
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4.5 21v-1.5a5 5 0 0 1 5-5h5a5 5 0 0 1 5 5V21",
  terminal: "m4 7 5 5-5 5m8 0h8",
  menu: "M4 6h16M4 12h16M4 18h16",
  panel: "M3 4h18v16H3z M9 4v16",
  close: "m6 6 12 12M18 6 6 18",
  search: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0z m-1 5 5 5",
  copy: "M8 8h12v12H8z M16 4H4v12",
  pulse: "M2 12h5l3-7 4 14 3-7h5",
  trend: "m3 16 5-5 4 4 8-9 M14 6h6v6",
  shield: "M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6z M6 12h3l2-4 2 8 2-4h3",
  sliders: "M4 7h16M4 17h16 M8 4v6 M16 14v6",
  inbox: "M4 5h16l2 8v6H2v-6z M2 13h6l2 3h4l2-3h6",
};

export function Icon({ name, size = 18, className }) {
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name] || paths.pulse} />
  </svg>;
}

export function Brand() {
  return <div className="brand"><img src="/eventguard.svg" alt="" width="40" height="40" />
    <div className="brand-copy"><strong>EventGuard</strong><span>API Resilience &amp; Monitoring</span></div></div>;
}
