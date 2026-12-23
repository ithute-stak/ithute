"use client";

import { BriefcaseBusiness, MailPlus, Settings2 } from "lucide-react";
import type { ReactNode } from "react";

type Shortcut = {
  label: string;
  icon: ReactNode;
  active: boolean;
  open: () => void;
};

const button = "relative grid h-11 w-11 shrink-0 place-items-center rounded-xl transition hover:bg-black/5 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#cdab50] dark:hover:bg-white/10";

export function MailIconRail({ folders, shortcuts = [], settings, external = false }: {
  folders: Shortcut[];
  shortcuts?: Shortcut[];
  settings: () => void;
  external?: boolean;
}) {
  const business = external ? "Business (hosted iMail account)" : "Business";
  function action(item: Shortcut) {
    return (
      <button type="button" key={item.label} title={item.label} aria-label={item.label}
        aria-current={item.active ? "page" : undefined} onClick={item.open}
        className={button + (item.active ? " bg-[color:var(--imail-folder)] text-[color:var(--imail-brand)] ring-1 ring-inset ring-[#cdab50]" : "")}>
        {item.icon}
      </button>
    );
  }
  return (
    <nav aria-label="Compact mailbox navigation"
      className="imail-icon-rail hidden min-h-0 w-[72px] shrink-0 flex-col items-center gap-2 border-r border-current/10 pt-3 pb-16 text-[color:var(--imail-forest)] dark:text-white lg:flex">
      <div className="flex min-h-0 w-full flex-1 flex-col items-center gap-1 overflow-y-auto py-1">
        {folders.map(action)}
        {shortcuts.length > 0 && <hr className="my-1 w-9 border-current/15" />}
        {shortcuts.map(action)}
      </div>
      <hr className="w-9 border-current/15" />
      <a href="/webmail/mobile/?workspace=business" aria-label={business} title={business} className={button}>
        <BriefcaseBusiness size={19} />
      </a>
      {!external && <a href="/webmail/external" title="Other email account" aria-label="Other email account" className={button}>
        <MailPlus size={19} />
      </a>}
      <button type="button" onClick={settings} title="Settings" aria-label="Settings" className={button}>
        <Settings2 size={19} />
      </button>
    </nav>
  );
}
