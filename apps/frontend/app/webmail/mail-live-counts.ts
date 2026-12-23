"use client";

import { API } from "./mail-types";

// Events are hints. Always fetch authenticated counts instead of trusting an
// event payload that may predate a read, a folder move or an account switch.
export function watchMailCounts(refresh: () => Promise<void | number>, external = false, changed?: () => void) {
  let active = true;
  let pending = false;
  let dirty = false;
  let connected = false;
  let messagesDirty = false;
  let queued: number | undefined;
  let retry: number | undefined;
  let stream: EventSource | undefined;
  let socket: WebSocket | undefined;
  let inboxTotal: number | undefined;
  let last = Date.now();

  async function run() {
    queued = undefined;
    if (!active) return;
    const signalled = messagesDirty && !document.hidden;
    if (signalled) {
      messagesDirty = false;
      changed?.();
    }
    if (pending) { dirty = true; return; }
    pending = true;
    try {
      const total = await refresh();
      // A delivery can precede the first stream snapshot or happen during an outage.
      if (active && typeof total === "number") {
        if (!signalled && inboxTotal !== total && !document.hidden) changed?.();
        inboxTotal = total;
      }
      last = Date.now();
    } catch {
      connected = false;
    } finally {
      pending = false;
      if (dirty) { dirty = false; schedule(); }
    }
  }

  function schedule() {
    if (active && queued === undefined) queued = window.setTimeout(run, 200);
  }

  function onChange() {
    messagesDirty = true;
    schedule();
  }

  function ready() {
    connected = true;
    onChange();
  }

  function degraded() {
    connected = false;
    if (!document.hidden && Date.now() - last > 5000) schedule();
  }

  function connect() {
    if (!active) return;
    try {
      if (external) {
        const url = new URL(API + "/webmail/external/events/ws", window.location.href);
        url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(url);
        socket.onmessage = event => {
          try {
            const { type } = JSON.parse(event.data);
            if (type === "ready") ready();
            if (type === "mailbox.changed") onChange();
            if (type === "degraded") degraded();
          } catch { degraded(); }
        };
        socket.onclose = event => {
          degraded();
          if (active && event.code !== 4401 && event.code !== 4403) retry = window.setTimeout(connect, 10000);
        };
      } else {
        stream = new EventSource(API + "/webmail/events/stream", { withCredentials: true });
        stream.addEventListener("ready", ready);
        for (const name of ["mailbox.changed", "flags_changed", "message_moved", "message_deleted", "changed"]) {
          stream.addEventListener(name, onChange);
        }
        stream.addEventListener("degraded", degraded);
        stream.onerror = degraded;
      }
    } catch { degraded(); }
  }

  function resume() { if (!document.hidden) onChange(); }
  connect();
  // Catch missed deliveries during the server's first IMAP snapshot.
  const initial = window.setTimeout(resume, 6500);
  const timer = window.setInterval(() => {
    if (!document.hidden && Date.now() - last >= (connected ? 20000 : 5000)) schedule();
  }, 5000);
  window.addEventListener("online", resume);
  window.addEventListener("focus", resume);
  document.addEventListener("visibilitychange", resume);
  return () => {
    active = false;
    window.clearTimeout(queued);
    window.clearTimeout(retry);
    window.clearTimeout(initial);
    window.clearInterval(timer);
    stream?.close();
    socket?.close();
    window.removeEventListener("online", resume);
    window.removeEventListener("focus", resume);
    document.removeEventListener("visibilitychange", resume);
  };
}
