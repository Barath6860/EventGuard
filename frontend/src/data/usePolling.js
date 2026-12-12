import { useCallback, useEffect, useRef, useState } from "react";

export function usePolling(key, read, interval = 5000) {
  const [result, setResult] = useState(null);
  const [working, setWorking] = useState(null);
  const task = useRef(null);
  const delay = useRef(interval);
  delay.current = interval;

  useEffect(() => {
    if (key == null) return;
    let timer, controller, pending;
    let cancelled = false;

    function schedule() {
      if (!cancelled && !document.hidden && delay.current > 0) timer = setTimeout(run, delay.current);
    }

    function run(visibleOnly = true) {
      if (cancelled || (visibleOnly && document.hidden)) return;
      if (pending) return pending;
      clearTimeout(timer);
      controller = new AbortController();
      const { signal } = controller;
      setWorking(key);
      pending = (async () => {
        try {
          const data = await read(signal);
          if (signal.aborted) return;
          setResult(previous => {
            const unchanged = previous?.key === key && JSON.stringify(previous.data) === JSON.stringify(data);
            return { key, data: unchanged ? previous.data : data, at: Date.now(), error: "" };
          });
          return true;
        } catch (error) {
          if (signal.aborted) return;
          setResult(previous => ({
            ...(previous?.key === key ? previous : { key }), error: error.message,
          }));
          return false;
        } finally {
          pending = null;
          if (!cancelled) {
            setWorking(null);
            schedule();
          }
        }
      })();
      return pending;
    }

    function onVisibility() {
      clearTimeout(timer);
      if (document.hidden) controller?.abort();
      else run();
    }

    // A timeout is scheduled only after the preceding fetch settles.
    task.current = run;
    document.addEventListener("visibilitychange", onVisibility);
    run();
    return () => {
      cancelled = true;
      clearTimeout(timer);
      controller?.abort();
      task.current = null;
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [key, read]);

  const refresh = useCallback(() => task.current?.(false), []);
  const current = result?.key === key ? result : null;
  return { data: current?.data, error: current?.error, at: current?.at, loading: key != null && working === key, refresh };
}
