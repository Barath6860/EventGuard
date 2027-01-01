import { pollDelay } from "./pollDelay.js";
import { watchStream } from "./stream.js";
import { useCallback, useEffect, useRef, useState } from "react";

export function usePolling(key, read, interval = 5000, url = null) {
  const [result, setResult] = useState(null);
  const [working, setWorking] = useState(null);
  const task = useRef(null);
  const delay = useRef(interval);
  delay.current = interval;

  useEffect(() => {
    if (key == null) return;
    let timer, controller, pending;
    let cancelled = false, streaming = false, stop;
    let failures = 0;
    function update(data) {
      failures = 0;
      setResult(previous => {
        const unchanged = previous?.key === key && JSON.stringify(previous.data) === JSON.stringify(data);
        return { key, data: unchanged ? previous.data : data, at: Date.now(), error: "", streaming };
      });
    }

    function start() {
      if (document.hidden) return;
      if (!url) return run();
      if (typeof EventSource === "undefined") return fallback();
      setWorking(key);
      stop = watchStream(url, data => {
        streaming = true;
        clearTimer();
        controller?.abort();
        setWorking(null);
        update(data);
      }, fallback);
    }

    function clearTimer() {
      clearTimeout(timer);
      timer = undefined;
    }

    function fallback() {
      const phase = streaming ? "interrupted" : "initial";
      streaming = false;
      setResult(previous => previous && { ...previous, streaming: false });
      // Repeated stream errors must never bypass an existing retry delay.
      if (!pending && timer === undefined) schedule(failures ? "repeat" : phase);
    }

    function schedule(phase = "repeat") {
      if (streaming || cancelled || document.hidden || delay.current <= 0) return;
      timer = setTimeout(run, pollDelay(delay.current, failures, phase));
    }

    function run(visibleOnly = true) {
      if (cancelled || (visibleOnly && document.hidden)) return;
      if (pending) return pending;
      clearTimer();
      controller = new AbortController();
      const { signal } = controller;
      setWorking(key);
      pending = (async () => {
        try {
          const data = await read(signal);
          if (signal.aborted) return;
          update(data);
          return true;
        } catch (error) {
          if (signal.aborted) return;
          failures++;
          setResult(previous => ({
            ...(previous?.key === key ? previous : { key }), error: error.message,
          }));
          return false;
        } finally {
          pending = null;
          if (!cancelled) {
            setWorking(null);
            if (!signal.aborted) schedule();
          }
        }
      })();
      return pending;
    }

    function onVisibility() {
      clearTimer();
      stop?.();
      streaming = false;
      controller?.abort();
      if (!document.hidden) start();
    }

    // A timeout is scheduled only after the preceding fetch settles.
    task.current = run;
    document.addEventListener("visibilitychange", onVisibility);
    start();
    return () => {
      stop?.();
      cancelled = true;
      clearTimer();
      controller?.abort();
      task.current = null;
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [key, read, url]);

  const refresh = useCallback(() => task.current?.(false), []);
  const current = result?.key === key ? result : null;
  return { streaming: current?.streaming, data: current?.data, error: current?.error, at: current?.at, loading: key != null && working === key, refresh };
}
