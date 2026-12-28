"use client";

import { API } from "./mail-types";
import { Check, LayoutPanelLeft, Monitor, Moon, RotateCcw, Settings2, Sun, X } from "lucide-react";
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

export type MailTheme = "system" | "light" | "dark" | "ithute";
export type MailDensity = "comfortable" | "compact";
export type ReadingPane = "right" | "bottom" | "none";

export type MailPreferences = {
  theme: MailTheme;
  themeOwner?: string;
  density: MailDensity;
  readingPane: ReadingPane;
  showPreview: boolean;
  openLinksNewTab: boolean;
  composeFullscreen: boolean;
  fontScale: "small" | "normal" | "large";
};

export const defaultMailPreferences: MailPreferences = {
  theme: "light",
  density: "comfortable",
  readingPane: "right",
  showPreview: true,
  openLinksNewTab: true,
  composeFullscreen: false,
  fontScale: "normal",
};

const STORAGE_KEY = "ithute-imail-preferences-v4";
const LEGACY_STORAGE_KEYS = ["ithute-imail-preferences-v3", "ithute-imail-preferences-v2"] as const;
const LEGACY_DENSITY_KEY = "ithute-webmail-density";
const PREFERENCES_EVENT = "ithute-imail-preferences-changed";
const THEMES: MailTheme[] = ["system", "light", "dark", "ithute"];

function normalizeStoredPreferences(stored: Partial<MailPreferences>): MailPreferences {
  let theme = stored.theme;
  if (!theme || !THEMES.includes(theme)) theme = defaultMailPreferences.theme;

  return {
    ...defaultMailPreferences,
    ...stored,
    theme,
    density: stored.density === "compact" ? "compact" : "comfortable",
    readingPane: ["right", "bottom", "none"].includes(String(stored.readingPane)) ? stored.readingPane as ReadingPane : defaultMailPreferences.readingPane,
    fontScale: ["small", "normal", "large"].includes(String(stored.fontScale)) ? stored.fontScale as MailPreferences["fontScale"] : defaultMailPreferences.fontScale,
  };
}

function readPreferences(): MailPreferences {
  const current = window.localStorage.getItem(STORAGE_KEY);
  if (current) return normalizeStoredPreferences(JSON.parse(current) as Partial<MailPreferences>);

  for (const key of LEGACY_STORAGE_KEYS) {
    const legacy = window.localStorage.getItem(key);
    if (!legacy) continue;
    const parsed = JSON.parse(legacy) as Partial<MailPreferences>;
    const migrated = normalizeStoredPreferences(parsed);
    const oldDensity = window.localStorage.getItem(LEGACY_DENSITY_KEY);
    if (oldDensity === "compact" || oldDensity === "comfortable") migrated.density = oldDensity;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(migrated));
    return migrated;
  }

  const oldDensity = window.localStorage.getItem(LEGACY_DENSITY_KEY);
  const initial = { ...defaultMailPreferences };
  if (oldDensity === "compact" || oldDensity === "comfortable") initial.density = oldDensity;
  return initial;
}

function persistPreferences(next: MailPreferences) {
  let saved = false;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    saved = true;
    window.localStorage.setItem(LEGACY_DENSITY_KEY, next.density);
  } finally {
    window.dispatchEvent(new CustomEvent(PREFERENCES_EVENT, { detail: { next, saved } }));
  }
}

const THEME_CHOICE = "imail-theme-choice";
const THEME_STATUS = "imail-theme-status";
let activeOwner = "";
let pending = Promise.resolve();

export function chooseTheme(theme: MailTheme) {
  window.dispatchEvent(new CustomEvent(THEME_CHOICE, { detail: theme }));
}

export function MailAppearanceSwitch() {
  const { preferences, setPreferences } = useMailPreferences();
  const Icon = preferences.theme === "system" ? Monitor : preferences.theme === "dark" ? Moon : Sun;
  return (
    <label title="Appearance" className="relative ml-auto grid h-10 w-10 shrink-0 place-items-center rounded-full border border-current/20 text-[color:var(--imail-brand)] hover:bg-black/5 focus-within:ring-2 focus-within:ring-[#cdab50] dark:text-white">
      <Icon size={18} aria-hidden="true" />
      <select aria-label="Appearance" value={preferences.theme}
        className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
        onChange={event => {
          const theme = event.target.value as MailTheme;
          chooseTheme(theme);
          setPreferences(current => ({ ...current, theme }));
        }}>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
        <option value="system">System</option>
        <option value="ithute">Ithute Green</option>
      </select>
    </label>
  );
}

export function ThemeStatus() {
  const [message, setMessage] = useState("");
  useEffect(() => {
    const status = (event: Event) => setMessage((event as CustomEvent<string>).detail);
    window.addEventListener(THEME_STATUS, status);
    return () => window.removeEventListener(THEME_STATUS, status);
  }, []);
  return <span role="status">{message || "Theme follows your mailbox across devices. Other display settings stay on this device."}</span>;
}

// One coordinator per authenticated workspace. Only user actions and the
// one-time import write to the API, never storage events or system changes.
export function useAccountTheme(mailbox: string, external = false) {
  const address = mailbox.trim().toLowerCase();
  useEffect(() => {
    if (!address) return;
    const owner = (external ? "external:" : "hosted:") + address;
    activeOwner = owner;
    const url = API + "/webmail/" + (external ? "external/" : "") + "appearance";
    let live = true;
    let version = 0;
    let reading = false;
    const status = (detail: string) => window.dispatchEvent(new CustomEvent(THEME_STATUS, { detail }));
    const apply = (theme: MailTheme) => {
      let current = defaultMailPreferences;
      try { current = readPreferences(); } catch { /* memory only */ }
      if (current.themeOwner === owner && current.theme === theme) return;
      try { persistPreferences({ ...current, themeOwner: owner, theme }); }
      catch { /* persistPreferences still updates this tab */ }
    };
    async function request(theme?: MailTheme, initialize = false) {
      const response = await fetch(url, {
        credentials: "include", cache: "no-store", signal: AbortSignal.timeout(15000),
        ...(theme ? {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ address, theme, initialize }), keepalive: true,
        } : {}),
      });
      if (!response.ok) throw Error("Theme sync unavailable");
      const data = await response.json();
      if (data.address !== address || (data.theme !== null && !THEMES.includes(data.theme))) {
        throw Error("Unexpected mailbox appearance");
      }
      return data.theme as MailTheme | null;
    }
    const save = (theme: MailTheme, initialize = false) => {
      const id = ++version;
      status("Saving mailbox theme…");
      pending = pending.then(async () => {
        try {
          const result = await request(theme, initialize);
          if (live && version === id && result) {
            apply(result);
            status("Theme saved to this mailbox.");
          }
        } catch {
          if (live && version === id) status("Theme not synced. Select it again to retry.");
        }
      });
    };
    const refresh = async () => {
      if (reading || document.hidden) return;
      reading = true;
      const id = version;
      try {
        await pending;
        if (!live || version !== id) return;
        const theme = await request();
        if (!live || version !== id) return;
        if (theme) {
          apply(theme);
          status("");
        } else {
          const raw = window.localStorage.getItem(STORAGE_KEY);
          const legacy = raw && JSON.parse(raw);
          if (legacy && !legacy.themeOwner && THEMES.includes(legacy.theme)) {
            apply(legacy.theme);
            save(legacy.theme, true);
          } else if (legacy?.themeOwner !== owner) {
            apply(defaultMailPreferences.theme);
          }
        }
      } catch {
        if (live && version === id) status("Theme sync unavailable. Showing device settings.");
      } finally {
        reading = false;
      }
    };
    const choose = (event: Event) => {
      const theme = (event as CustomEvent<MailTheme>).detail;
      if (THEMES.includes(theme)) save(theme);
    };
    window.addEventListener(THEME_CHOICE, choose);
    window.addEventListener("focus", refresh);
    window.addEventListener("online", refresh);
    document.addEventListener("visibilitychange", refresh);
    const timer = window.setInterval(refresh, 30000);
    void refresh();
    return () => {
      live = false;
      activeOwner = "";
      window.clearInterval(timer);
      window.removeEventListener(THEME_CHOICE, choose);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("online", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [address, external]);
}

export function useMailPreferences() {
  const [preferences, setPreferencesState] = useState<MailPreferences>(defaultMailPreferences);
  const [saved, setSaved] = useState(true);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const sync = (event?: Event) => {
      if (event instanceof CustomEvent && event.detail?.next) {
        setPreferencesState(event.detail.next);
        setSaved(event.detail.saved);
        return;
      }
      try {
        const local = readPreferences();
        setPreferencesState(current => activeOwner && local.themeOwner && local.themeOwner !== activeOwner
          ? { ...local, theme: current.theme, themeOwner: activeOwner } : local);
        setSaved(true);
      } catch {
        setPreferencesState(defaultMailPreferences);
        setSaved(false);
      }
    };

    sync();
    setReady(true);

    const onStorage = (event: StorageEvent) => {
      if (!event.key || event.key === STORAGE_KEY || LEGACY_STORAGE_KEYS.includes(event.key as typeof LEGACY_STORAGE_KEYS[number]) || event.key === LEGACY_DENSITY_KEY) sync();
    };
    window.addEventListener("storage", onStorage);
    window.addEventListener(PREFERENCES_EVENT, sync);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener(PREFERENCES_EVENT, sync);
    };
  }, []);

  const setPreferences = useCallback((value: MailPreferences | ((current: MailPreferences) => MailPreferences)) => {
    setPreferencesState((current) => {
      const next = typeof value === "function" ? value(current) : value;
      queueMicrotask(() => {
        try {
          persistPreferences(activeOwner ? { ...next, themeOwner: activeOwner } : next);
        } catch {
          // Browser storage can be blocked; the current mounted instance still updates.
        }
      });
      return next;
    });
  }, []);

  const resetPreferences = useCallback(() => {
    chooseTheme(defaultMailPreferences.theme);
    setPreferences(defaultMailPreferences);
  }, [setPreferences]);

  return { preferences, setPreferences, resetPreferences, ready, saved };
}

export function resolvedTheme(theme: MailTheme) {
  if (theme !== "system") return theme;
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches) return "dark";
  return "light";
}

function subscribeToSystemTheme(notify: () => void) {
  const media = window.matchMedia?.("(prefers-color-scheme: dark)");
  media?.addEventListener("change", notify);
  return () => media?.removeEventListener("change", notify);
}

export function useResolvedTheme(theme: MailTheme) {
  const system = useSyncExternalStore(subscribeToSystemTheme,
    () => resolvedTheme("system"), () => "light" as const);
  return theme === "system" ? system : theme;
}

type SettingsPanelProps = {
  saved?: boolean;
  open: boolean;
  onClose: () => void;
  preferences: MailPreferences;
  setPreferences: (value: MailPreferences | ((current: MailPreferences) => MailPreferences)) => void;
  onReset: () => void;
  displayName?: string;
  signatureHtml?: string;
  onDisplayNameChange?: (value: string) => void;
  onSignatureChange?: (value: string) => void;
  onSaveAccount?: () => void | Promise<void>;
  savingAccount?: boolean;
};

function OptionButton({ active, title, subtitle, onClick, icon }: { active: boolean; title: string; subtitle?: string; onClick: () => void; icon?: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`imail-settings-option flex min-h-12 w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition ${active ? "border-[color:var(--imail-action)] bg-[color:var(--imail-folder)] text-[color:var(--imail-brand)] shadow-sm dark:border-blue-400 dark:bg-blue-400/10 dark:text-blue-100" : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50 dark:border-white/10 dark:bg-white/[.035] dark:text-slate-200 dark:hover:bg-white/[.06]"}`}
    >
      {icon ? <span className="imail-settings-option-icon grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-300">{icon}</span> : null}
      <span className="min-w-0 flex-1">
        <span className="imail-settings-option-title block text-sm font-bold">{title}</span>
        {subtitle ? <span className="imail-settings-option-subtitle mt-0.5 block text-[11px] font-medium text-slate-500 dark:text-slate-400">{subtitle}</span> : null}
      </span>
      {active ? <Check size={17} className="imail-settings-check shrink-0 text-[color:var(--imail-action)] dark:text-blue-300" /> : null}
    </button>
  );
}

export function MailSettingsPanel({
  saved = true,
  open,
  onClose,
  preferences,
  setPreferences,
  onReset,
  displayName = "",
  signatureHtml = "",
  onDisplayNameChange,
  onSignatureChange,
  onSaveAccount,
  savingAccount = false,
}: SettingsPanelProps) {
  if (!open) return null;

  const update = <K extends keyof MailPreferences>(key: K, value: MailPreferences[K]) => {
    if (key === "theme") chooseTheme(value as MailTheme);
    setPreferences((current) => ({ ...current, [key]: value }));
  };

  return (
    <div className="imail-settings-overlay fixed inset-0 z-[110] flex justify-end bg-slate-950/20 backdrop-blur-[2px]" onMouseDown={(event) => { if (event.currentTarget === event.target) onClose(); }}>
      <aside className="imail-settings-drawer h-full w-full max-w-[430px] overflow-y-auto border-l border-slate-200 bg-[#f8fafd] shadow-[-22px_0_70px_rgba(15,23,42,.16)] dark:border-white/10 dark:bg-[#101817]">
        <div className="imail-settings-header sticky top-0 z-10 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/95 px-5 backdrop-blur dark:border-white/10 dark:bg-[#101817]/95">
          <span className="imail-settings-header-icon grid h-9 w-9 place-items-center rounded-xl bg-[color:var(--imail-folder)] text-[color:var(--imail-action)] dark:bg-white/10 dark:text-blue-300"><Settings2 size={18} /></span>
          <div className="min-w-0 flex-1"><p className="text-sm font-black text-slate-900 dark:text-white">iMail settings</p><p className="imail-settings-header-subtitle text-[11px] font-medium text-slate-500 dark:text-slate-400">Personalize your mailbox workspace</p></div>
          <button type="button" onClick={onClose} className="imail-settings-close grid h-9 w-9 place-items-center rounded-full text-slate-500 hover:bg-slate-100 dark:hover:bg-white/10" aria-label="Close settings"><X size={18} /></button>
        </div>

        <div className="imail-settings-body space-y-7 p-5">
          <section className="imail-settings-section">
            <h2 className="imail-settings-section-title text-xs font-black uppercase tracking-[.15em] text-slate-500 dark:text-slate-400">Appearance</h2>
            <p className="mt-2 text-sm" role="status">{saved ? <ThemeStatus /> : "Browser storage unavailable."}</p>
            <div className="imail-settings-grid imail-settings-grid-appearance mt-3 grid grid-cols-2 gap-2">
              <OptionButton active={preferences.theme === "light"} title="Light" subtitle="White with forest green and gold" onClick={() => update("theme", "light")} icon={<Sun size={16} />} />
              <OptionButton active={preferences.theme === "ithute"} title="Ithute Green" subtitle="Brand-forward workspace" onClick={() => update("theme", "ithute")} icon={<span className="text-xs font-black text-emerald-800">!T</span>} />
              <OptionButton active={preferences.theme === "dark"} title="Dark" subtitle="Low-light mode" onClick={() => update("theme", "dark")} icon={<Moon size={16} />} />
              <OptionButton active={preferences.theme === "system"} title="System" subtitle="Follow this device automatically" onClick={() => update("theme", "system")} icon={<Monitor size={16} />} />
            </div>
          </section>

          <section className="imail-settings-section">
            <h2 className="imail-settings-section-title text-xs font-black uppercase tracking-[.15em] text-slate-500 dark:text-slate-400">Reading layout</h2>
            <div className="imail-settings-grid imail-settings-grid-reading mt-3 space-y-2">
              <OptionButton active={preferences.readingPane === "right"} title="Reading pane on right" subtitle="Inbox and message stay visible together" onClick={() => update("readingPane", "right")} icon={<LayoutPanelLeft size={16} />} />
              <OptionButton active={preferences.readingPane === "bottom"} title="Reading pane below" subtitle="Wide message list above the reader" onClick={() => update("readingPane", "bottom")} icon={<LayoutPanelLeft size={16} className="rotate-90" />} />
              <OptionButton active={preferences.readingPane === "none"} title="Open messages full width" subtitle="Classic single-page reading" onClick={() => update("readingPane", "none")} icon={<Monitor size={16} />} />
            </div>
          </section>

          <section className="imail-settings-section">
            <h2 className="imail-settings-section-title text-xs font-black uppercase tracking-[.15em] text-slate-500 dark:text-slate-400">Inbox density</h2>
            <div className="imail-settings-grid imail-settings-grid-density mt-3 grid grid-cols-2 gap-2">
              <OptionButton active={preferences.density === "comfortable"} title="Comfortable" subtitle="Roomier rows" onClick={() => update("density", "comfortable")} />
              <OptionButton active={preferences.density === "compact"} title="Compact" subtitle="More mail on screen" onClick={() => update("density", "compact")} />
            </div>
            <label className="imail-settings-toggle mt-3 flex items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white px-3.5 py-3 dark:border-white/10 dark:bg-white/[.035]">
              <span className="min-w-0"><span className="block text-sm font-bold text-slate-800 dark:text-slate-100">Message previews</span><span className="imail-settings-toggle-subtitle block text-[11px] text-slate-500 dark:text-slate-400">Show a short body snippet in the inbox</span></span>
              <input type="checkbox" checked={preferences.showPreview} onChange={(event) => update("showPreview", event.target.checked)} className="h-4 w-4 shrink-0 accent-[color:var(--imail-action)]" />
            </label>
            <label className="imail-settings-toggle mt-2 flex items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white px-3.5 py-3 dark:border-white/10 dark:bg-white/[.035]">
              <span className="min-w-0"><span className="block text-sm font-bold text-slate-800 dark:text-slate-100">Compose full screen by default</span><span className="imail-settings-toggle-subtitle block text-[11px] text-slate-500 dark:text-slate-400">Best for longer documents and proposals</span></span>
              <input type="checkbox" checked={preferences.composeFullscreen} onChange={(event) => update("composeFullscreen", event.target.checked)} className="h-4 w-4 shrink-0 accent-[color:var(--imail-action)]" />
            </label>
          </section>

          <section className="imail-settings-section">
            <h2 className="imail-settings-section-title text-xs font-black uppercase tracking-[.15em] text-slate-500 dark:text-slate-400">Reading</h2>
            <div className="imail-settings-grid imail-settings-grid-font mt-3 grid grid-cols-3 gap-2">
              {(["small", "normal", "large"] as const).map((size) => <OptionButton key={size} active={preferences.fontScale === size} title={size[0].toUpperCase() + size.slice(1)} onClick={() => update("fontScale", size)} />)}
            </div>
            <label className="imail-settings-toggle mt-3 flex items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white px-3.5 py-3 dark:border-white/10 dark:bg-white/[.035]">
              <span className="min-w-0"><span className="block text-sm font-bold text-slate-800 dark:text-slate-100">Open links in a new tab</span><span className="imail-settings-toggle-subtitle block text-[11px] text-slate-500 dark:text-slate-400">Keeps iMail open while browsing a link</span></span>
              <input type="checkbox" checked={preferences.openLinksNewTab} onChange={(event) => update("openLinksNewTab", event.target.checked)} className="h-4 w-4 shrink-0 accent-[color:var(--imail-action)]" />
            </label>
          </section>

          {(onDisplayNameChange || onSignatureChange) ? (
            <section className="imail-settings-section">
              <h2 className="imail-settings-section-title text-xs font-black uppercase tracking-[.15em] text-slate-500 dark:text-slate-400">Account identity</h2>
              <div className="imail-settings-account mt-3 space-y-3 rounded-2xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-white/[.035]">
                {onDisplayNameChange ? <label className="block"><span className="text-xs font-bold text-slate-600 dark:text-slate-300">Display name</span><input value={displayName} onChange={(event) => onDisplayNameChange(event.target.value)} className="mt-1.5 h-11 w-full rounded-xl border border-slate-200 bg-transparent px-3 text-sm outline-none focus:border-[color:var(--imail-action)] focus:ring-4 focus:ring-blue-500/10 dark:border-white/10" placeholder="Name shown to recipients" /></label> : null}
                {onSignatureChange ? <label className="block"><span className="text-xs font-bold text-slate-600 dark:text-slate-300">Signature</span><textarea value={signatureHtml} onChange={(event) => onSignatureChange(event.target.value)} rows={5} className="imail-settings-signature mt-1.5 w-full resize-y rounded-xl border border-slate-200 bg-transparent px-3 py-2.5 text-sm outline-none focus:border-[color:var(--imail-action)] focus:ring-4 focus:ring-blue-500/10 dark:border-white/10" placeholder="Your name, title, phone or closing message" /><span className="imail-settings-account-help mt-1 block text-[10px] text-slate-500">Plain text or simple HTML is supported by your account signature.</span></label> : null}
                {onSaveAccount ? <button type="button" disabled={savingAccount} onClick={() => void onSaveAccount()} className="h-10 w-full rounded-full bg-[color:var(--imail-action)] text-xs font-black text-white transition hover:bg-[color:var(--imail-brand)] disabled:opacity-60">{savingAccount ? "Saving…" : "Save account settings"}</button> : null}
              </div>
            </section>
          ) : null}

          <button type="button" onClick={onReset} className="imail-settings-reset flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs font-bold text-slate-600 hover:bg-slate-50 dark:border-white/10 dark:bg-white/[.035] dark:text-slate-300 dark:hover:bg-white/[.06]"><RotateCcw size={15} /> Reset layout preferences</button>
        </div>
      </aside>
    </div>
  );
}
