# Milestone 14 — EventGuard React dashboard

EventGuard has a standalone mock dashboard. The existing backend continues to own the business and delivery workflow. The dashboard's controls use deterministic fixtures and locally simulated interactions. The header labels that source as **Mock data** on each page. The current model card includes historical experimental figures with a small-sample note.

## Run it

~~~powershell
Set-Location frontend
npm ci
npm run dev
~~~

Open http://127.0.0.1:5173. For a production build run npm run build. For the built preview use npm run preview -- --port 5180. Run npm test from frontend for the Node test suite.

The only app dependencies are React and React DOM. Vite is a development dependency for serving, bundling and preview. JavaScript and JSX are compiled by Vite. Native SVG, Canvas and CSS cover the charts, icons and animations, keeping chart and animation libraries out of the bundle. Playwright and its video encoder are optional local verification tools outside the project dependency tree. To repeat the Chrome check from the repository root with the dev server running:

~~~powershell
$tools = Join-Path $env:TEMP 'eventguard-browser-tools'
npm install --prefix $tools playwright
node (Join-Path $tools 'node_modules/playwright/cli.js') install ffmpeg
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $tools 'node_modules/playwright/index.mjs'
$env:EVENTGUARD_RECORD = '1'
node scripts/verify_dashboard.mjs
~~~

Change EVENTGUARD_CHROME if Chrome lives somewhere other than the script's default Windows path. Leave EVENTGUARD_RECORD unset to run checks and screenshots alone.

## Component map

~~~text
frontend/
  index.html              Vite entry and brand favicon
  src/
    main.jsx               Mounts React in StrictMode
    App.jsx                Navigation, mock adapter, selected item, preferences, toasts
    data/mock.js           Synthetic fixtures, paging, filters, retry eligibility
    data/chart.js          Series segments and axis ranges
    ui/
      Shell.jsx            Sidebar, header and mobile navigation
      Charts.jsx           SVG trends, markers, keyboard inspection, status donut
      NetworkCursor.jsx    Pointer refs, native fallback and Canvas frame loop
      Icons.jsx            EventGuard brand and reusable stroke icons
      Primitives.jsx       Badges, dialogs, controls, counters, skeletons, toasts
    pages/
      Overview.jsx         Counts, rate, delivery trend, status donut, recent activity
      Events.jsx           Search, filters, paging, timeline and mock retry
      Metrics.jsx          Five feature charts, range and window quality
      Alerts.jsx           Alert filters, model card, decision threshold and evidence
    styles.css             Tokens, layout, contrast, focus, animations and breakpoints
  test/dashboard.test.js  Data and retry contract regression tests
~~~

- **React and JSX.** React renders components from a tree. JSX is the HTML-like syntax used to write that tree. A component receives props from its parent. The overview receives mock data as a prop and passes filtered rows to charts and tables.
- **State and hooks.** App state tracks the active page, snapshot and selected item. Events keeps its filter and page choices close to its table. When state changes, React updates the affected components. useMemo derives a page, a chart range or totals from existing state. useRef stores a DOM reference or mutable timing state independently of rendering. useEffect sets up and releases resources at lifecycle boundaries, including navigation listeners and chart ResizeObservers.
- **Responsive design.** CSS Grid adapts desktop cards into two columns on phones and individual chart panels into one column. Small screens use a native modal navigation drawer. Tables scroll internally. The top bar remains readable with a narrower layout.
- **Animations.** CSS transitions handle hover, button feedback, the active sidebar tab and width changes. Short CSS keyframes handle page entrances, chart strokes, drawers and loading. A per-counter frame loop interpolates numbers. Prefers-reduced-motion disables or skips the motion effects. Native dialogs provide focus trapping; closing restores focus.
- **Visual tokens.** Warm graphite backgrounds, raised charcoal surfaces and subtle bronze-toned borders keep tables readable. Green indicates delivery success, amber highlights pending or scheduled work, and red marks failures and active anomalies. Blue marks selections and data traces. UTC times, values and identifiers use tabular or monospace text. A custom shield and pulse mark also serves as the favicon.

## Canvas and chart details

The cursor draws an 8.4-pixel emerald dot at the pointer and a trailing ring roughly 46 pixels wide at rest. Mouse movement updates coordinates outside React state. Each frame moves the ring part of the remaining distance, so it eases toward the pointer. The ring expands over buttons, links and cards and contracts briefly on a click. The fixed backdrop and hero contain visible SVG nodes. Distance determines which nearby nodes receive links and how transparent those links are. The transparent canvas never takes pointer events.

The canvas caps its pixel ratio at 1.75, and the frame loop stops about 600 ms after the pointer settles. Hiding the tab, leaving the viewport, disabling the preference and unmounting all clear the active cursor. CSS and pointer media queries disable the effect on coarse or non-hover devices. Keyboard navigation, text fields, charts and native dialogs keep their normal pointer behavior. The browser restores its native pointer before the canvas is initialized and whenever it is inactive.

SVG charts show units, UTC ranges, keyboard inspection, tooltips and anomaly markers. A missing value finishes a line segment, so the next observation starts a new segment. Sparse windows can contain observed attempts and still have no P95 or model score. The read-only score scale in an alert uses that alert's recorded model version and threshold. It represents anomaly evidence; developers still investigate causes separately.

## Mock data and the Milestone 15 seam

The mock adapter returns event fields, attempt history, window metrics and alert evidence in the FastAPI field shapes. The full fixture array supports local search and demo totals. The real list API currently supports exact filters and pagination, so server-wide text search and global totals should be revisited in Milestone 15. The local payload preview is explicitly a mock-only field. FastAPI intentionally omits stored payment payloads.

When the user confirms a mock retry, the adapter checks status, last failure, Retry-After, expected attempt count and the two manual slots. A reservation increments the manual count and moves the event to RETRY_SCHEDULED. It keeps the original event identity and attempt history in memory. Reloading starts a fresh demo. Running the feature does not contact FastAPI or the receiver. Milestone 15 can replace the mock adapter with calls to the existing endpoints and have the server enforce retry safety.

## Manual verification

1. On Overview, hover a chart anomaly and inspect the timestamp, score and threshold. Toggle the error and timeout series, then switch the range.
2. On Events, filter by status or source, change the page size and paginate. Open evt_11245 to inspect its six attempts and the synthetic payload. Confirm one mock retry and check that the six recorded attempts remain.
3. On Metrics, open 60m and inspect the empty and sparse windows. A missing P95 stays a gap. On Anomaly Alerts, filter an inactive record or the historical model, then inspect the decision and five supporting metrics.
4. Collapse the sidebar, use Tab and Escape, and resize to phone and tablet widths. Toggle the cursor on desktop, then compare the same UI with operating-system reduced motion enabled.

## Captures

- [Desktop overview](milestone-14-media/01-desktop-overview.png)
- [Events](milestone-14-media/02-events.png) and [delivery timeline](milestone-14-media/03-event-details.png)
- [Metrics](milestone-14-media/04-metrics.png)
- [Anomaly alerts](milestone-14-media/05-anomaly-alerts.png) and [anomaly evidence](milestone-14-media/06-anomaly-details.png)
- [Mock retry confirmation](milestone-14-media/07-manual-retry.png)
- [Mobile overview](milestone-14-media/08-mobile-overview.png)
- [Network cursor](milestone-14-media/09-network-cursor.png) and [button hover](milestone-14-media/10-cursor-button-hover.png)
- [Chrome demonstration recording](milestone-14-media/dashboard-demo.webm)

## Interview and practice

- **Why use a ref for pointer position?** The animation only needs the latest coordinates. A ref or local effect variable can change without triggering a React render every frame.
- **What does an effect cleanup do?** It removes listeners, stops animation frames and releases resources before the component is removed or its effect changes.
- **Why does a sparse P95 create a gap?** The observation is unavailable. A zero would falsely imply zero-millisecond latency and mislead the viewer.
- **Where will real retry policy live?** In FastAPI and PostgreSQL. The UI will surface eligibility and handle the server's response, including concurrent or stale requests.

**Practice.** Add a tooltip that explains the numerator and denominator of delivery success rate. Use the same fixture counts and keep the historical synthetic and local evaluation figures separate from the operational mock counts.

## Verified results

The Milestone 13 pre-implementation audit reviewed 34 staged paths and found no credential-pattern matches. Its backend rerun passed 136 tests, and the reviewed baseline was committed as 7d2661c. The dashboard implementation lives separately from the backend.

- The Vite development server rendered the dashboard at loopback port 5173. Chrome 158 checked desktop (1440 × 1000), tablet (768 × 1024) and a touch phone (390 × 664 CSS viewport).
- Five Node tests passed. They cover combined event filters and pagination, reservation identity and history, stale and concurrent reservations, unavailable retry reasons, null chart gaps, and historical model fixtures.
- The production build succeeded in 321 ms. It produced 267.44 kB of JavaScript (83.20 kB gzip) and 26.97 kB of CSS (7.33 kB gzip). Chrome loaded the built preview and rendered all four routes. Windows blocked the default preview port 4173, so the production preview used 5180.
- Browser checks exercised filters, range and series switching, sparse and empty chart tooltips, clipboard, timeline, modal focus restoration, mock retry and notifications. The desktop cursor was sampled at the pointer and checked for expansion, contraction and idle-frame cleanup. The browser check also covered reduced motion, touch fallback and a single cursor instance across navigation.
- The initial Milestone 14 cursor production-preview frame sample used the same 110 pointer frames per condition. Median frame intervals were 16.7 ms both ways. P95 was 16.8 ms with effects off and 17.4 ms with effects on. One frame with effects on exceeded 25 ms, compared with zero with effects off. This is a local Chrome measurement.
- The functional Chrome run captured ten screenshots and one recording. It reported zero console errors or warnings and zero requests to the backend ports. The mock retry kept the event's six existing attempts.
- The post-implementation backend suite passed 136 tests in 136.51 seconds, with the existing Starlette test-client deprecation warning.

## Visual refinement after the first Milestone 14 review

The supplied screenshot informed the emerald-on-dark palette, the cursor ring and the way cursor links reach fixed dots. EventGuard uses its own dashboard layout and shield-centered network diagram. The Overview header carries the main diagram, and subtle fixed nodes remain visible across the workspace.

NetworkBackdrop.jsx renders the persistent SVG coordinates. NetworkCursor.jsx measures them after layout changes, then Canvas connects the pointer to the five nearest visible nodes within 158 pixels. Distance affects brightness. Connections ease in and fade out when the cursor moves to another group. Nearby endpoints brighten while the ring follows the pointer and contracts briefly on click. The effect has native-pointer fallbacks for touch, text fields, charts and dialogs, and the frame loop settles when motion stops. The network-theme.css layer introduces the enlarged header, emerald navigation accents and stronger panel hierarchy.

The screenshots in this guide and the demo recording show the revised dashboard. The unit suite now includes a nearest-node proximity test. The Chrome script also asserts that the cursor's rendered lines terminate on actual stationary SVG nodes and switch groups when the pointer moves across the diagram.
- The revised frontend passed six Node tests and the Vite build (270.51 kB JS, 84.25 kB gzip). Chrome completed the full dashboard check with no console errors or warnings and no requests to FastAPI. All ten images and the video were regenerated.

The backdrop also includes two looping layers of dots drifting upward at different speeds. The fixed cursor targets remain separate, so the emerald links stay anchored. The effects toggle pauses the drift, and the system reduced-motion preference leaves the backdrop still.

## Local JWT sign-in

The matching sign-in page uses the dashboard's graphite surfaces and emerald network. The browser talks to the FastAPI auth routes through Vite's same-origin /api/auth proxy. Successful sign-in places a one-hour signed JWT in an HttpOnly cookie; JavaScript receives only the username and session expiry. FastAPI checks the signature, issuer, audience and expiry. Logout clears the cookie.

For a fresh workspace, run the following from the project root and then start the FastAPI intake and frontend as documented:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-auth.txt
.\.venv\Scripts\python.exe -m scripts.setup_local_auth
~~~

The default setup prompts for the operator password. Passing --generate creates an initial credential file in the ignored .env.auth-local directory. The server config stores a salted password digest and signing key separately. The setup command leaves an existing account intact. The new auth routes are loopback-only and do not enforce JWTs on the existing local monitoring endpoints. Dashboard fixtures and retry actions still use the mock adapter.

Verified in Chrome with the local FastAPI service. The test rejected incorrect credentials, observed the HttpOnly session cookie, confirmed the dashboard survived refresh, and verified that signing out removed the cookie. The sign-in image in milestone-14-media/11-sign-in.png was captured with empty fields. The full backend suite passed 141 tests, the frontend suite passed six tests, and the production build succeeded.

## Alert interaction verification

The alert title was the only click target in the original card. Chrome hit testing confirmed that the card body received clicks and that the cursor, fixed node layer and drifting dots all had pointer-events set to none. The full card is now a native button, with a visible View details label and a focus outline. The drawer shows the exact stored score and threshold, complete UTC timestamps, the original model version and all five metrics. Hover, focus or press either scale marker to inspect its value. The explanation describes the threshold decision and leaves cause investigation to delivery history.

Chrome opened the correct drawer from all six card bodies, including the inactive and historical-model examples. It checked Escape, focus restoration, marker controls and phone layout. The same run checked overview navigation and charts, event filters and pagination, delivery timeline and mock retry, metric tooltips, and alert filters. The skip link now focuses page content without changing the current route. Six frontend tests and the production build passed. The dashboard continues to use mock data.

## Compact layout and interaction verification

The Overview starts with the four summary cards immediately below the topbar. Its former hero diagram was removed. The fixed background nodes and two upward-drifting particle layers still render, and the Canvas cursor links to the fixed nodes. The topbar formats the current date in UTC and refreshes it every 30 seconds, while the sidebar identifies the monitoring data as mock.

### What caused the interaction issues

- Event selection was wired to the event-key button and the right-hand arrow. The other cells had no handler. The shared table now opens the selected row from any ordinary cell. The native event-key button provides keyboard activation and a focus return target. Clicks on buttons use their own handlers, so the copy button only copies the full ID. Dragging to select cell text leaves the drawer closed.
- The alert card title was the only original click target. The existing full-card buttons were verified against all six fixture IDs, and Overview alert buttons now have matching accessible labels. The drawers retain stored values, three UTC timestamps, the interactive score scale, and the five feature values. The explanation describes the comparison with the stored threshold.
- Chrome reported that all three decorative layers had pointer-events set to none. The overlays did not intercept table, alert, chart, or form interactions.
- In the first phone run, the absolutely positioned, visually hidden Details column heading escaped the scrolling table and expanded the page to 935 CSS pixels in a 390-pixel viewport. That shifted the event drawer's Close button. Positioning the scroll container keeps the heading inside it and leaves excess table width scrollable within the table.
- The Retry event button always used primary styling. Only eligible events now receive that style. For an ineligible event, the disabled button references the visible reason via aria-describedby. The existing mock scheduling rules and budgets still apply.

### Reproduce the verification

From the repository root, with the local auth service and frontend running:

~~~powershell
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:TEMP 'eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_dashboard.mjs
~~~

On 11 December 2026, all six Node tests passed and Vite built in 1.27 seconds. The build produced 275.68 kB of JavaScript (85.74 kB gzip) and 34.08 kB of CSS (9.07 kB gzip). The browser script passed all 14 check groups in Chrome at 1440 px desktop, 768 px tablet and 390 px touch phone, including a 320 px topbar check. It asserted viewport fit against the configured device width. Chrome reported zero unexpected console errors or warnings and zero direct requests to backend ports. It exercised the existing same-origin JWT login proxy, while monitoring content and retry used mock data.

For a manual replay, click the source on an Overview event and the status or attempts cell on an Events row. Compare each drawer's ID with the row. Then press Escape, use Tab to reach the event key and press Enter. Try copying an ID and selecting source text with a drag. Open a delivered event and a retry-eligible failed event to compare both button states. On Anomaly Alerts, click different parts of two cards and compare their ID, score, threshold and five metrics. Repeat on a touch phone and close each drawer with its Close button.

**Interview practice.** Why keep a real event-key button inside the table? A native button supports focus and keyboard activation without changing the meaning of the surrounding table row and cells. What lets the cursor cover the page without swallowing clicks? The browser excludes decorative layers from hit testing when they use pointer-events: none.

The captures above were refreshed for this refinement, including Overview, Events, Event Details, Anomaly Alerts, and Anomaly Details. The optional demo recording shows the earlier layout. Mock retry reservations reset when the dashboard reloads.

## Trailing cursor refinement

The latest design uses a 6 px dot and a thin, 43 px sage ring on the existing dark theme. The dot follows the mouse directly. The ring covers part of the remaining distance each frame, then centers on the dot and stops requesting frames. Cursor links, glow, and click pulses were removed. The background dots still drift independently. The same cursor component is used on sign-in and the dashboard and keeps native pointer behavior for text inputs, touch and reduced motion.

The [updated cursor capture](milestone-14-media/09-network-cursor.png) and [button hover capture](milestone-14-media/10-cursor-button-hover.png) show the new style. The nearest-node unit test was retired with the removed code. The browser verification checks the dot size, trailing motion, resting position, absence of lines, and successful button clicks.

## Sign-in navigation

After successful credential validation, AuthGate replaces the current URL fragment with #overview before mounting App. App reads that fragment to select the page, then Shell uses the selection for the active sidebar link and breadcrumb. Mounting a fresh dashboard starts with empty drawer and filter state. On refresh, AuthGate restores a valid session and App reads the existing fragment. Fresh sign-in applies a 300 ms dashboard fade that respects reduced motion.

Chrome exercised the real local sign-in, session and logout endpoints. The tests covered an unauthenticated Metrics deep link, rejected credentials, Overview after login, valid refresh on Anomaly Alerts, logout, simulated advancement of the browser clock through the configured expiry with a retry modal open, and clean re-login. The separate backend auth test suite rejected an expired JWT. This checkout still has the one-hour absolute JWT expiry configured in backend/app/auth.py. No idle policy or account details card was present in the source reviewed.

Run from the project root:

~~~powershell
npm --prefix frontend test
npm --prefix frontend run build
.\.venv\Scripts\python.exe -m pytest -q tests/test_auth.py
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_dashboard.mjs
~~~

Five frontend tests, five auth tests, the Vite production build and all 14 Chrome check groups passed. The auth suite emitted the existing Starlette TestClient deprecation warning.

## Idle and absolute session expiry

Idle expiry is one hour after the latest accepted activity. Absolute expiry is eight hours after sign-in. The JWT and the HttpOnly cookie expire at the earlier of the two. For example, a 09:00 sign-in with the last accepted activity at 10:30 times out at 11:30. Continuous activity still ends the session at 17:00.

- **Sign in.** FastAPI checks the password and signs the login time and last activity time into the JWT. The browser receives the account display information and the two deadlines.
- **Read.** GET /api/auth/session validates the JWT and returns its existing deadlines. Refresh and return-to-tab checks use this route. Monitoring requests do not renew the session.
- **Renew.** AuthGate listens for trusted clicks, keyboard input and wheel events in the visible dashboard. It sends POST /api/auth/renew at most once every 15 seconds during ordinary use. The server validates the origin, signature, and both expiry limits before reissuing the cookie. It also skips reissuing within 15 seconds of the last recorded activity. The original login time stays in the token. These intervals coalesce nearby input, so very closely spaced activity can be represented by the earlier accepted input. Cursor movement, automatic animations and polling send no renewal.
- **Warn and expire.** The modal appears about two minutes before the effective expiry. Its idle version can continue the session or sign out. Its absolute version requires another login. Expired token requests return 401, and AuthGate returns to sign-in at the deadline. If the tab sleeps, the deadline is checked on return.

The account card displays the local Admin role label and the authenticated account's optional display_name. This install uses Barath, set in the ignored local auth configuration. New installs can specify --display-name with scripts.setup_local_auth. The collapsed card reveals the text on hover or keyboard focus. The separate Mock data marker identifies the dashboard fixtures.

### Verification setup

The everyday commands below use the local preview. The controlled-clock browser cases additionally use two isolated loopback processes, FastAPI on port 8017 and Vite on 5177. The FastAPI test launcher wraps backend.app.auth.session_now to read integer Unix seconds from EVENTGUARD_VERIFY_CLOCK, falling back to real time when the file is absent. Vite proxies /api/auth to 8017 with changeOrigin disabled. Point EVENTGUARD_DASHBOARD_URL at 5177 and set the same clock path for scripts/verify_dashboard.mjs. Playwright advances both clocks and sends real requests through the proxy. The production server has no clock override.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix frontend test
npm --prefix frontend run build
$env:EVENTGUARD_PLAYWRIGHT = Join-Path $env:LOCALAPPDATA 'Temp/eventguard-browser-tools/node_modules/playwright/index.mjs'
node scripts/verify_dashboard.mjs
~~~

The full backend run passed 144 tests with one existing Starlette TestClient deprecation warning. Five frontend tests and the Vite production build passed. Chrome exercised both expiry warnings, continuation, the absolute cap, polling, refresh, 401 responses, logout, the profile tooltip, and touch layout.

[Expanded dashboard](milestone-14-media/01-desktop-overview.png) · [Collapsed account](milestone-14-media/13-account-collapsed.png) · [Mobile account](milestone-14-media/14-account-mobile.png) · [Idle warning](milestone-14-media/15-session-idle-warning.png) · [Absolute warning](milestone-14-media/16-session-absolute-warning.png)

**Local-demo limits.** Renewal keeps the HttpOnly, SameSite=Strict cookie and same-origin checks. Cookies use Secure on HTTPS. Logout clears the browser cookie. A copied JWT remains usable until its own signed deadline because the local design has no server-side revocation list. This sign-in protects the dashboard UI and auth endpoints. The existing loopback monitoring API authorization is independent. Older one-hour tokens require a fresh sign-in after the change.

**Interview practice.** Why keep the original login time when issuing a new cookie? Why should a status check leave the idle deadline alone? For practice, sign in, read the session twice in the browser Network panel, and then trigger a renewal after 15 seconds. Compare the idle and absolute deadlines across all three responses.
