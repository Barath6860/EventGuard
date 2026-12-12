import React, { useCallback, useEffect, useRef, useState } from "react";
import App from "./App.jsx";
import { Brand, Icon } from "./ui/Icons.jsx";
import TrailingCursor from "./ui/TrailingCursor.jsx";
import { NetworkBackdrop } from "./ui/NetworkBackdrop.jsx";
import { Dialog } from "./ui/Primitives.jsx";

const WARNING_MS = 120_000;
const RENEWAL_INTERVAL_MS = 15_000;
const EXPIRED = "Your session expired. Sign in again to continue.";

async function authRequest(action, { body, signal } = {}) {
  let response;
  try {
    const post = action !== "session";
    response = await fetch("/api/auth/" + action, {
      method: post ? "POST" : "GET", credentials: "same-origin", cache: "no-store", signal,
      ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Could not reach the local sign-in service. Try again.");
  }
  if (action !== "login" && response.status === 401) return null;
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok || !data?.username) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "The local sign-in service is unavailable.");
  }
  return data;
}

function SignIn({ checking, error, onSignIn }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [problem, setProblem] = useState("");
  const [effects] = useState(() => {
    try { return localStorage.getItem("eventguard.cursor") !== "false"; }
    catch { return true; }
  });

  async function submit(event) {
    event.preventDefault();
    if (submitting || checking) return;
    setProblem("");
    setSubmitting(true);
    try {
      const session = await authRequest("login", { body: { username, password } });
      setPassword("");
      onSignIn(session);
    } catch (failure) {
      setProblem(failure.message);
      setPassword("");
    } finally {
      setSubmitting(false);
    }
  }

  return <main className="sign-in workspace">
    <NetworkBackdrop animated={effects} />
    <section className="sign-in-card" aria-labelledby="signin-heading">
      <Brand />
      <h1 id="signin-heading">Sign in to EventGuard</h1>
      <form onSubmit={submit} aria-busy={checking || submitting}>
        <label htmlFor="sign-in-username">Username</label>
        <input id="sign-in-username" name="username" autoComplete="username" maxLength={64} required
          value={username} onChange={event => setUsername(event.target.value)} />
        <label htmlFor="sign-in-password">Password</label>
        <div className="sign-in-password">
          <input id="sign-in-password" name="password" autoComplete="current-password" maxLength={256} required
            type={showPassword ? "text" : "password"} value={password} onChange={event => setPassword(event.target.value)} />
          <button className="button bare" type="button" onClick={() => setShowPassword(show => !show)}
            aria-label={showPassword ? "Hide password" : "Show password"}>
            <Icon name={showPassword ? "eyeOff" : "eye"} size={17} />
          </button>
        </div>
        {(problem || error) && <p className="sign-in-error" role="alert">{problem || error}</p>}
        <button className="button primary sign-in-submit" disabled={checking || submitting} type="submit">
          <Icon name={checking || submitting ? "refresh" : "right"} className={checking || submitting ? "spinning" : ""} />
          {checking ? "Checking session…" : submitting ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </section>
    <TrailingCursor enabled={effects} layoutKey="sign-in" />
  </main>;
}

function SessionWarning({ remaining, absolute, onContinue, onSignOut }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const seconds = Math.ceil(remaining / 1000);
  const time = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");

  async function act(action) {
    setBusy(true);
    setError("");
    try { await action(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  }

  return <Dialog title="Session ending soon" variant="modal" dismissible={false} showClose={false}>
    <div className="confirmation">
      <span className="confirmation-icon"><Icon name="clock" size={23} /></span>
      <p>{absolute ? "You’re reaching the eight-hour session limit. Sign in again to start a new session." :
        "You’ve been inactive. Continue your session to stay signed in."}</p>
      <div className="confirm-info"><span>Time remaining</span><strong className="mono">{time}</strong></div>
      {error && <p className="sign-in-error" role="alert">{error}</p>}
      <div className="confirm-actions">
        <button className="button" disabled={busy} onClick={() => act(onSignOut)}>Sign out</button>
        {!absolute && <button className="button primary" disabled={busy} onClick={() => act(onContinue)}>Continue session</button>}
      </div>
    </div>
  </Dialog>;
}

export default function AuthGate() {
  const [session, setSession] = useState(null);
  const [checking, setChecking] = useState(true);
  const [justSignedIn, setJustSignedIn] = useState(false);
  const [error, setError] = useState("");
  const [remaining, setRemaining] = useState(null);
  const renewal = useRef(null);
  const lastRequestAt = useRef(-Infinity);
  const signingOut = useRef(false);
  const expiresAt = session ? Date.parse(session.expires_at) : null;

  const expire = useCallback(() => {
    setSession(null);
    setError(EXPIRED);
  }, []);

  useEffect(() => {
    window.addEventListener("eventguard:session-expired", expire);
    return () => window.removeEventListener("eventguard:session-expired", expire);
  }, [expire]);

  useEffect(() => {
    const controller = new AbortController();
    authRequest("session", { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setSession(value); })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message); })
      .finally(() => { if (!controller.signal.aborted) setChecking(false); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (expiresAt === null) return undefined;
    let timer;
    function tick() {
      const left = expiresAt - Date.now();
      if (left <= 0) {
        expire();
        return;
      }
      setRemaining(left <= WARNING_MS ? left : null);
      timer = window.setTimeout(tick, left > WARNING_MS ? left - WARNING_MS : Math.min(left, 1000));
    }
    tick();
    return () => window.clearTimeout(timer);
  }, [expiresAt, expire]);

  const renew = useCallback(() => {
    if (signingOut.current) return;
    if (renewal.current) return renewal.current;
    lastRequestAt.current = Date.now();
    const pending = authRequest("renew").then(value => {
      if (signingOut.current) return;
      if (!value || Date.parse(value.expires_at) <= Date.now()) expire();
      else {
        if (Date.parse(value.expires_at) - Date.now() > WARNING_MS) setRemaining(null);
        setSession(current => current ? value : current);
      }
    }).finally(() => { renewal.current = null; });
    renewal.current = pending;
    return pending;
  }, [expire]);

  useEffect(() => {
    if (expiresAt === null) return undefined;
    const controller = new AbortController();
    function activity(event) {
      if (!event.isTrusted || document.hidden || signingOut.current ||
          event.target.closest?.("[data-sign-out], [data-timezone-control]") || Date.now() >= expiresAt - WARNING_MS ||
          Date.now() - lastRequestAt.current < RENEWAL_INTERVAL_MS) return;
      renew()?.catch(() => { /* Try again on the next eligible interaction. */ });
    }
    async function checkOnReturn() {
      if (document.hidden || signingOut.current || renewal.current) return;
      try {
        const value = await authRequest("session", { signal: controller.signal });
        if (controller.signal.aborted || signingOut.current || renewal.current) return;
        if (!value || Date.parse(value.expires_at) <= Date.now()) expire();
        else setSession(current => current && Date.parse(value.expires_at) >= Date.parse(current.expires_at) ? value : current);
      } catch { /* The deadline timer still applies when the server is unreachable. */ }
    }
    const events = ["click", "input", "keydown", "wheel"];
    events.forEach(type => window.addEventListener(type, activity, { passive: true }));
    document.addEventListener("visibilitychange", checkOnReturn);
    return () => {
      controller.abort();
      events.forEach(type => window.removeEventListener(type, activity));
      document.removeEventListener("visibilitychange", checkOnReturn);
    };
  }, [expiresAt, expire, renew]);

  async function logout() {
    signingOut.current = true;
    try {
      await renewal.current?.catch(() => {});
      await authRequest("logout");
      setError("");
      setSession(null);
    } finally {
      signingOut.current = false;
    }
  }

  function completeSignIn(value) {
    // Set the route before App reads it on mount. Session restoration keeps the existing route.
    window.history.replaceState(null, "", "#overview");
    setError("");
    setRemaining(null);
    lastRequestAt.current = -Infinity;
    setJustSignedIn(true);
    setSession(value);
  }

  return session ? <>
    <App onSignOut={logout} justSignedIn={justSignedIn} account={session} />
    {remaining !== null && <SessionWarning remaining={remaining}
      absolute={expiresAt === Date.parse(session.absolute_expires_at)} onContinue={renew} onSignOut={logout} />}
  </> :
    <SignIn checking={checking} error={error} onSignIn={completeSignIn} />;
}
