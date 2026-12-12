# Dashboard timezone display

EventGuard starts in **IST** and offers **UTC** beside the topbar clock. The choice applies to all four dashboard pages as soon as it changes. It survives navigation, refresh and sign-out followed by sign-in. Browsers with storage disabled retain the choice until the document reloads.

## How it works

Distributed services use UTC as a common reference when they compare timestamps across machines, calculate retry deadlines and group attempts into metric windows. Operators can choose IST to read those same times against their local clock. IST is five hours and thirty minutes ahead of UTC. For example, 31 December 2026 at 20:00 UTC appears as 1 January 2027 at 01:30 IST.

- `frontend/src/data/timezone.js` uses `Intl.DateTimeFormat` with `Asia/Kolkata` or `UTC`. The browser derives the local calendar date and clock time for the same instant. Missing values display an em dash.
- `frontend/src/ui/Timezone.jsx` supplies the shared React context and native radio buttons. It stores only the preference under `eventguard.timezone` in localStorage. The storage listener synchronizes tabs on the same origin. The provider sits above authentication, so signing out does not clear this preference.
- The reusable `Timestamp` component displays the selected zone and preserves the original value in the semantic `time` element. Charts use the same formatter for their axis ticks, timezone context and tooltips.
- Retry and session countdowns subtract the current epoch time from the deadline. Both inputs describe an instant independently of the display timezone. Changing the radio selection updates React state and localStorage. It also bypasses the top-level session renewal activity handler, so the switch alone sends zero API requests.
- Backend timestamps, the 60-second metric windows, five-second telemetry checks and Isolation Forest are unaffected. The browser formats the timestamps the services already return. Each service keeps applying its own existing deadlines and rules.

## Changed files

| Area | Files |
| --- | --- |
| Formatter, context and control | `frontend/src/data/timezone.js`, `frontend/src/ui/Timezone.jsx`, `frontend/src/main.jsx` |
| Layout, refresh and authentication activity | `frontend/src/ui/Shell.jsx`, `frontend/src/styles.css`, `frontend/src/App.jsx`, `frontend/src/AuthGate.jsx` |
| Page timestamps, ranges and charts | `frontend/src/pages/Events.jsx`, `frontend/src/pages/Metrics.jsx`, `frontend/src/pages/Alerts.jsx`, `frontend/src/ui/Charts.jsx`, `frontend/src/ui/Primitives.jsx` |
| Verification | `frontend/test/timezone.test.js`, `scripts/verify_timezone.mjs`, `docs/timezone-evidence/` |
| Documentation | `docs/timezone.md`, `ROADMAP.md` |

## Verified results

- The complete frontend suite passed **14/14** tests, including both conversion directions, date, month and year rollover, missing values and preference persistence.
- The native Vite production build and the build using the Docker frontend's existing receiver URL passed. The latter contained the expected receiver URL and the `Asia/Kolkata` formatter. Docker Engine is unavailable on the host, so container runtime verification remains pending.
- Chrome passed the browser script on the native development server and again on the Vite production preview. Each run exercised all four pages with the actual local FastAPI service. Desktop checks covered the chart axis and tooltip, event details, alert evidence, keyboard selection, reload on the selected route, logout and re-login, and zero requests caused by switching. Emulated tablet and phone checks exercised all four pages and both choices. The phone check covered reduced motion and a 320 px viewport.
- Targeted browser-only response fixtures supplied a scored window and a scheduled retry at predictable times. A controlled browser clock verified the retry and session countdowns stayed identical across timezone switches. These checks did not insert database records. No backend regression suite was rerun for the presentation-only change.
- Preferences are scoped to the browser origin and profile. A fresh origin starts in IST. Browser device emulation does not replace testing on physical hardware.

From the project folder in PowerShell, with the local API and dashboard running:

```powershell
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_timezone.mjs
```

For the production preview, run `npm --prefix frontend run preview -- --port 5191 --strictPort` in another terminal. Set `$env:EVENTGUARD_DASHBOARD_URL = 'http://127.0.0.1:5191/'` before running the browser script again. The script reads ignored local demo sign-in data by default. Use `EVENTGUARD_LOGIN_FILE` for a different local file and `EVENTGUARD_TIMEZONE_EVIDENCE` to choose a different screenshot directory.

## Captures

- Overview [before, UTC](timezone-evidence/before-utc-overview.png), [after, IST](timezone-evidence/after-ist-overview.png), [after, UTC](timezone-evidence/after-utc-overview.png).
- Event drawer [before, UTC](timezone-evidence/before-utc-event.png) and [after, IST](timezone-evidence/after-ist-event.png).
- Anomaly Alerts on [tablet](timezone-evidence/after-tablet.png) and [phone](timezone-evidence/after-mobile.png).

## Interview preparation

1. **Why use UTC in the backend?** It gives all components a common basis for ordering events, enforcing deadlines and aggregating windows.
2. **How can the date change while the instant stays the same?** Timezone formatting changes the local calendar and clock used to represent the instant. The epoch value stays identical.
3. **Why does a retry countdown stay the same?** It uses the difference between two epoch timestamps, which gives elapsed or remaining time independently of the display zone.
4. **Where is the preference stored?** In localStorage for the current browser origin. React state makes the change immediate and localStorage makes it survive reload.

Practice: add a formatter test for a UTC timestamp that becomes midnight on the next day in IST. Assert that UTC formatting still shows the original date.
