"use client";

import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
export let hostedWatchers = 0;
import { API } from "./mail-types";

// Events are hints. Always fetch authenticated counts instead of trusting an
// event payload that may predate a read, a folder move or an account switch.
export function watchMailCounts(refresh: (signalled: boolean, snapshot?: unknown) => Promise<void>, external = false, pages = false, sent = false) {
  let active = true;
  let pending = false;
  let dirty = false;
  let connected = false;
  let messagesDirty = false;
  let queued: number | undefined;
  let retry: number | undefined;
  let stream: EventSource | undefined;
  let socket: WebSocket | undefined;
  let last = Date.now();

  async function run() {
    queued = undefined;
    if (!active || (external && document.hidden)) return;
    if (pending) { dirty = true; return; }
    pending = true;
    const signalled = messagesDirty;
    messagesDirty = false;
    try {
      await refresh(signalled);
      last = Date.now();
    } catch {
      messagesDirty = true;
      connected = false;
    } finally {
      pending = false;
      if (dirty) { dirty = false; schedule(); }
    }
  }

  function schedule() {
    if (active && queued === undefined) queued = window.setTimeout(run, external ? 200 : 35);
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
        stream = new EventSource(API + "/webmail/events/stream" + (sent ? "?sent=true" : pages ? "?pages=true" : ""), { withCredentials: true });
        if (pages || sent) stream.addEventListener(sent ? "sent.page" : "inbox.page", event => {
          if (!active) return;
          try {
            const snapshot = JSON.parse((event as MessageEvent).data);
            connected = true;
            last = Date.now();
            // A pushed page supersedes an older, pending poll immediately.
            void refresh(true, snapshot).catch(onChange);
          } catch { onChange(); }
        });
        stream.addEventListener("ready", ready);
        for (const name of ["inbox.changed", "mailbox.changed", "flags_changed", "message_moved", "message_deleted", "changed"]) {
          stream.addEventListener(name, onChange);
        }
        stream.addEventListener("degraded", degraded);
        stream.onerror = degraded;
      }
    } catch { degraded(); }
  }

  function resume() { if (!document.hidden) onChange(); }
  if (!external) hostedWatchers++;
  connect();
  // Catch missed deliveries during the server's first IMAP snapshot.
  const initial = window.setTimeout(resume, 6500);
  const timer = window.setInterval(() => {
    if (!document.hidden && Date.now() - last >= (connected ? 20000 : external ? 5000 : 650)) schedule();
  }, external ? 5000 : 750);
  window.addEventListener("online", resume);
  window.addEventListener("focus", resume);
  document.addEventListener("visibilitychange", resume);
  return () => {
    if (!external) hostedWatchers--;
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

type Count = { name: string; unseen: number; messages: number };
type Row = { uid: string; seen: boolean };
type MailFetch = (path: string, init?: RequestInit) => Promise<Response>;

// A single state transition covers both the visible page and the mailbox-wide
// totals. Never derive a mailbox total from a filtered or paginated list.
export function useMailboxRows<T extends Row>() {
  const [view, setView] = useState<{ messages: T[]; counts: Count[] }>({ messages: [], counts: [] });
  const countsRevision = useRef(0);
  const setMessages: Dispatch<SetStateAction<T[]>> = useCallback((value: SetStateAction<T[]>) => {
    setView(old => ({ ...old, messages: typeof value === "function" ? value(old.messages) : value }));
  }, []);
  const setCounts = useCallback((counts: Count[]) => setView(old => ({ ...old, counts })), []);
  const confirmFlags = useCallback((folder: string, ids: Set<string>, patch: { seen?: boolean; flagged?: boolean }) => {
    ++countsRevision.current;
    setView(old => {
      let delta = 0;
      const messages = old.messages.map(row => {
        if (!ids.has(row.uid)) return row;
        if (patch.seen !== undefined && Boolean(row.seen) !== patch.seen) delta += patch.seen ? -1 : 1;
        return { ...row, ...patch };
      });
      const counts = delta ? old.counts.map(row => row.name === folder
        ? { ...row, unseen: Math.max(0, Math.min(row.messages, row.unseen + delta)) } : row) : old.counts;
      return { messages, counts };
    });
  }, []);
  return { ...view, setView, countsRevision, setMessages, setCounts, confirmFlags };
}

export function useLiveMailbox<T extends Row>(
  view: ReturnType<typeof useMailboxRows<T>>, fetchMail: MailFetch, address: string,
  folder: string, submitted: string, limit: number, offset: number, paused: boolean,
  setSelected: Dispatch<SetStateAction<T | null>>, setTotal?: (total: number) => void, onNotice?: (text: string) => void,
) {
  const { counts, countsRevision, setView } = view;
  const latest = useRef(counts);
  useEffect(() => { latest.current = counts; }, [counts]);
  const external = !setTotal;
  useEffect(() => {
    if (!address || paused) return;
    let stopped = false;
    let lastPage = Date.now();
    const firstPage = !external && !submitted && !offset && limit === 50;
    const pages = firstPage && folder === "INBOX";
    const sent = firstPage && folder === "Sent";
    const stop = watchMailCounts(async (signalled, snapshot) => {
      const revision = ++countsRevision.current;
      const stale = () => stopped || revision !== countsRevision.current;
      const params = new URLSearchParams({ folder, limit: String(limit), offset: String(offset) });
      if (submitted) params.set("q", submitted);
      const get = async (path: string) => {
        const response = await fetchMail(path, { cache: "no-store", signal: AbortSignal.timeout(25000) });
        if (response.status === 401 && !stale()) window.location.assign(external ? "/webmail/external" : "/webmail");
        if (!response.ok) throw Error("Mailbox unavailable");
        return response.json();
      };
      const page = () => get(`/messages?${params}`);
      const loadPage = signalled || Date.now() - lastPage >= 30000;
      const before = latest.current.find(row => row.name === folder);
      let payload;
      let next: Count[];
      if (snapshot !== undefined) {
        const pushed = snapshot as {address: string; folder: string; items: T[]; counts: Count[]; total: number};
        if ((!pages && !sent) || pushed?.address !== address || pushed.folder !== folder ||
            !Array.isArray(pushed.items) || !Array.isArray(pushed.counts) ||
            !Number.isInteger(pushed.total) || pushed.items.length !== Math.min(limit, pushed.total) ||
            !pushed.counts.some(row => row.name === folder && row.messages === pushed.total)) {
          throw Error("Incomplete live inbox");
        }
        payload = pushed;
        next = pushed.counts;
      } else if (external) {
        const [data, rows] = await Promise.all([get("/folder-counts"), loadPage ? page() : undefined]);
        if (stale() || !Array.isArray(data.items)) return;
        next = data.items;
        payload = rows;
        const probe = next.find(row => row.name === folder);
        if (!payload && (before?.messages !== probe?.messages || before?.unseen !== probe?.unseen)) {
          payload = await page();
        }
      } else {
        const totals = async (): Promise<Count[]> => {
          const data = await get("/folder-counts?live=true");
          if (data.address !== address || !Array.isArray(data.items)) throw Error("Mailbox unavailable");
          return data.items;
        };
        next = loadPage ? [] : await totals();
        if (stale()) return;
        const probe = next.find(row => row.name === folder);
        if (loadPage || before?.messages !== probe?.messages || before?.unseen !== probe?.unseen) {
          payload = await get('/messages?' + params + '&live=true');
          if (stale() || (payload.address && payload.address !== address)) return;
          // A poll can land in the middle of a burst. Use the page's totals.
          next = Array.isArray(payload.counts) && payload.address === address ? payload.counts : await totals();
        }
      }
      if (stale()) return;
      const oldInbox = latest.current.find(row => row.name.toUpperCase() === "INBOX");
      const inbox = next.find(row => row.name.toUpperCase() === "INBOX");
      const arrived = !external && oldInbox && inbox && inbox.messages > oldInbox.messages && inbox.unseen > oldInbox.unseen;
      const notify = () => {
        if (!arrived) return;
        onNotice?.("New mail in Inbox");
        if (document.hidden) window.dispatchEvent(new Event("ithute:mailbox-refreshed"));
      };
      const after = next.find(row => row.name === folder);
      if (!payload) {
        latest.current = next;
        setView(old => ({ ...old, counts: next }));
        notify();
        return;
      }
      if (stale() || !Array.isArray(payload.items)) return;
      const messages: T[] = payload.items;
      if (!external && payload.address && payload.address !== address) return;
      if (!external && !submitted && after && typeof payload.total === "number" &&
          (payload.total !== after.messages || (!offset && !payload.skipped && messages.length === payload.total &&
          messages.filter(row => !row.seen).length !== after.unseen))) {
        throw Error("Mailbox changed during refresh");
      }
      latest.current = next;
      lastPage = Date.now();
      setView({ messages, counts: next });
      notify();
      setTotal?.(Number(payload.total || 0));
      setSelected(current => {
        const row = current && messages.find(item => item.uid === current.uid);
        return current && row && row.seen !== current.seen ? { ...current, seen: row.seen } : current;
      });
    }, external, pages, sent);
    return () => { stopped = true; stop(); };
  }, [address, countsRevision, external, fetchMail, folder, limit, offset, paused, setSelected, setTotal, setView, submitted, onNotice]);
}
