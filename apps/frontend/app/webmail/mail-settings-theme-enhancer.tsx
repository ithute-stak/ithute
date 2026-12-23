"use client";

import { Check, Leaf, Monitor, Moon, Sun } from "lucide-react";
import { type MailTheme, useMailPreferences } from "./mail-preferences";

const options: Array<{ value: MailTheme; title: string; subtitle: string; icon: React.ReactNode }> = [
  { value: "light", title: "Light", subtitle: "White with forest green and gold", icon: <Sun size={17} /> },
  { value: "ithute", title: "Ithute Green", subtitle: "Brand-forward Ithute workspace", icon: <Leaf size={17} /> },
  { value: "dark", title: "Dark", subtitle: "Comfortable low-light workspace", icon: <Moon size={17} /> },
  { value: "system", title: "System", subtitle: "Follow this device automatically", icon: <Monitor size={17} /> },
];

export function MailSettingsThemeEnhancer() {
  const { preferences, setPreferences, ready, saved } = useMailPreferences();
  if (!ready) return null;
  return (
    <div className="imail-internal-theme-settings">
    <div className="imail-internal-theme-content">
      <div className="imail-internal-theme-heading">
        <div>
          <p className="imail-internal-theme-title">Mailbox theme</p>
          <p className="imail-internal-theme-copy">{saved ? "Saved in this browser for all iMail accounts." : "Browser storage unavailable. Changes apply to this tab only."}</p>
        </div>
        <span className="imail-internal-theme-default">iMail Light default</span>
      </div>
      <div className="imail-internal-theme-grid">
        {options.map((option) => {
          const active = preferences.theme === option.value;
          return (
            <button
              key={option.value}
              type="button"
              aria-pressed={active}
              data-active={active ? "true" : "false"}
              onClick={() => setPreferences((current) => ({ ...current, theme: option.value }))}
              className="imail-internal-theme-option"
            >
              <span className="imail-internal-theme-icon">{option.icon}</span>
              <span className="imail-internal-theme-text">
                <strong>{option.title}</strong>
                <small>{option.subtitle}</small>
              </span>
              {active ? <Check size={17} className="imail-internal-theme-check" /> : null}
            </button>
          );
        })}
      </div>
    </div>
    </div>
  );
}
