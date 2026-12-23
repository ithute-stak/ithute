"use client";

import { useEffect, useRef, useState } from "react";
import { API } from "./mail-types";

export function useMailSidebar(mailbox: string, notify: (text: string) => void, external = false) {
  const address = mailbox.trim().toLowerCase();
  const url = API + "/webmail/" + (external ? "external/" : "") + "appearance/sidebar";
  const [saved, setSaved] = useState({ address: "", collapsed: false });
  const selected = useRef(false);
  const revision = useRef(0);
  const writes = useRef(Promise.resolve());

  useEffect(() => {
    const id = ++revision.current;
    selected.current = false;
    const restore = async () => {
      if (!address) return;
      await writes.current;
      if (revision.current !== id) return;
      try {
        const response = await fetch(url, {
          credentials: "include", cache: "no-store", signal: AbortSignal.timeout(8000),
        });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (revision.current !== id || data.address !== address) return;
        selected.current = data.collapsed === true;
        setSaved({ address, collapsed: selected.current });
      } catch {
        if (revision.current === id) notify("Could not restore your sidebar preference.");
      }
    };
    void restore();
    return () => { revision.current++; };
  }, [address, url, notify]);

  function toggleSidebar() {
    if (!address) return;
    const collapsed = !selected.current;
    selected.current = collapsed;
    setSaved({ address, collapsed });
    const id = ++revision.current;
    // Submit rapid clicks in order. A delayed sign-in read cannot undo a click.
    writes.current = writes.current.then(async () => {
      try {
        const response = await fetch(url, {
          method: "PUT", credentials: "include", keepalive: true,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ address, collapsed }), signal: AbortSignal.timeout(8000),
        });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (data.address !== address || data.collapsed !== collapsed) throw Error();
      } catch {
        if (revision.current === id) notify("Sidebar changed here, but could not be saved to your account.");
      }
    });
  }

  return {
    sidebarCollapsed: saved.address === address && saved.collapsed,
    toggleSidebar,
    flushSidebar: () => writes.current,
  };
}
