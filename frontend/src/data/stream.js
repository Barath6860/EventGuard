export function streamUrl(view, filters = {}) {
  const params = new URLSearchParams({ view });
  for (const [name, value] of Object.entries(filters)) {
    if (value != null && value !== "") params.set(name, value);
  }
  return "/api/dashboard/stream?" + params;
}

// Reopen with the latest session cookie. Every connection gets a full snapshot.
export function watchStream(url, receive, fallback) {
  let source, retry, watchdog;
  let backoff = 2000;
  function close() {
    clearTimeout(retry);
    clearTimeout(watchdog);
    source?.close();
    source = null;
  }
  function failed() {
    close();
    fallback();
    retry = setTimeout(connect, backoff + Math.random() * 500);
    backoff = Math.min(backoff * 2, 30000);
  }
  function connect() {
    try {
      const current = new EventSource(url);
      source = current;
      watchdog = setTimeout(failed, 4000);
      current.addEventListener("ping", () => {
        if (current !== source) return;
        clearTimeout(watchdog);
        watchdog = setTimeout(failed, 20000);
      });
      current.onerror = () => { if (current === source) failed(); };
      current.onmessage = event => {
        if (current !== source) return;
        let data;
        try { data = JSON.parse(event.data); }
        catch { failed(); return; }
        clearTimeout(watchdog);
        watchdog = setTimeout(failed, 20000);
        backoff = 2000;
        receive(data);
      };
    } catch { failed(); }
  }
  connect();
  return close;
}
