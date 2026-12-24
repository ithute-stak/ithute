"use client";

import { useEffect } from "react";

import { webmail } from "./mail-types";

import styles from "./reader.module.css";

const hint = /\b(?:verification|verify|passcode|one[ -]time|otp|sign[ -]in|login code)\b/i;

function decorateMessage(root: HTMLElement) {
  for (const node of root.querySelectorAll<HTMLElement>("div,p,pre")) {
    if (node.children.length === 0 && node.nextElementSibling?.matches("h2") && node.style.fontWeight) {
      node.classList.add(styles.kicker);
    }
    const before = node.previousElementSibling;
    const value = node.textContent?.trim() || "";
    if (node.matches("p") && node.firstElementChild?.matches("b,strong") &&
        node.firstElementChild.textContent?.trim().endsWith(":") &&
        value.startsWith(node.firstElementChild.textContent.trim())) {
      node.classList.add(styles.detail);
    }
    if (node.children.length || !/^\d{4,8}$/.test(value) || node.closest("a,blockquote")) continue;
    if (!hint.test(before?.textContent || "") && !hint.test(before?.previousElementSibling?.textContent || "")) continue;
    const panel = document.createElement("div");
    panel.className = styles.panel;
    const label = document.createElement("div");
    label.textContent = "Verification code";
    const digits = document.createElement("strong");
    digits.dir = "ltr";
    digits.textContent = value;
    label.append(digits);
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "Copy code";
    copy.setAttribute("aria-live", "polite");
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(value);
        copy.textContent = "Copied";
      } catch {
        window.getSelection()?.selectAllChildren(digits);
        copy.textContent = "Selected · Copy manually";
      }
      window.setTimeout(() => { copy.textContent = "Copy code"; }, 2400);
    });
    panel.append(label, copy);
    node.nextElementSibling?.classList.add(styles.afterCode);
    node.replaceWith(panel);
  }
}

// Work inside an inert template. No sender URL reaches a live image element.
function safeFragment(html: string) {
  const template = document.createElement("template");
  template.innerHTML = html;
  const fragment = template.content;
  fragment.querySelectorAll("script,style,iframe,object,embed,form,svg,math,link,meta,video,audio,source").forEach(el => el.remove());
  for (const el of fragment.querySelectorAll<HTMLElement>("*")) {
    for (const attr of Array.from(el.attributes)) {
      if (!["alt","title","href","src","width","height","style","colspan","rowspan","dir","align"].includes(attr.name) ||
          (attr.name === "src" && el.localName !== "img") || (attr.name === "href" && el.localName !== "a")) {
        el.removeAttribute(attr.name);
      }
    }
    // Retain typography without sender-controlled layout, colours or resources.
    const css = el.style;
    const fontSize = css.fontSize;
    const keep = ["font-weight","font-style","text-align","text-decoration","vertical-align"]
      .map(key => [key, css.getPropertyValue(key)]);
    el.removeAttribute("style");
    if (/^\d{1,2}px$/.test(fontSize)) css.fontSize = Math.max(13, Math.min(32, parseInt(fontSize, 10))) + "px";
    for (const [key, val] of keep) {
      if (/^(?:bold|normal|[1-9]00|italic|left|right|center|justify|underline|line-through|middle|top|bottom)$/i.test(val)) {
        css.setProperty(key, val);
      }
    }
    if (el.localName === "img") {
      const src = el.getAttribute("src") || "";
      if (src.length > 683000 || !/^data:image\/(?:png;base64,iVBOR|jpeg;base64,\/9j\/)[A-Za-z0-9+/]*={0,2}$/.test(src)) {
        el.replaceWith(el.getAttribute("alt") || "");
        continue;
      }
      el.removeAttribute("height");
    }
  }
  return fragment;
}

const URL_RE = /(https?:\/\/[^\s<>"']+|www\.[^\s<>"']+)/gi;
const TRAILING_RE = /[),.;:!?]+$/;
const INTERNAL_MESSAGE_SELECTOR = ".imail-route-webmail [data-imail-message-body='true']";
const UID_RE = /^\d+$/;
type MessageTarget = {
  uid: string;
  folder: string;
  key: string;
};

type RichMessageContent = {
  body_html?: string;
  has_html?: boolean;
  remote_images_blocked?: number;
  remote_images_total?: number;
  remote_images_shown?: boolean;
};

const richContentRequests = new Map<string, Promise<RichMessageContent | null>>();

function splitTrailing(value: string) {
  const match = value.match(TRAILING_RE);
  if (!match) return { token: value, trailing: "" };
  return { token: value.slice(0, -match[0].length), trailing: match[0] };
}

function currentMessageTarget(): MessageTarget | null {
  const params = new URLSearchParams(window.location.search);
  const uid = params.get("message") || "";
  if (!UID_RE.test(uid)) return null;
  const folder = params.get("folder") || "INBOX";
  return { uid, folder, key: `${folder}\u0000${uid}` };
}

function appendLinkifiedText(parent: HTMLElement, value: string) {
  let cursor = 0;
  let index = 0;

  for (const match of value.matchAll(URL_RE)) {
    const start = match.index ?? 0;
    if (start > cursor) parent.append(document.createTextNode(value.slice(cursor, start)));

    const raw = match[0];
    const { token, trailing } = splitTrailing(raw);
    if (!token) {
      parent.append(document.createTextNode(raw));
      cursor = start + raw.length;
      continue;
    }

    const anchor = document.createElement("a");
    anchor.href = /^https?:\/\//i.test(token) ? token : `https://${token}`;
    anchor.textContent = token;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer nofollow";
    anchor.className = "imail-detected-link break-all";
    anchor.dataset.imailDetectedLink = String(index++);
    parent.append(anchor);
    if (trailing) parent.append(document.createTextNode(trailing));
    cursor = start + raw.length;
  }

  if (cursor < value.length) parent.append(document.createTextNode(value.slice(cursor)));
}

function buildMailLine(line: string) {
  const quoteMatch = line.match(/^\s*(>+)\s?(.*)$/);
  const quoted = Boolean(quoteMatch);
  const value = quoted ? quoteMatch?.[2] || "" : line;
  if (quoted && !value.trim()) return null;

  const row = document.createElement("div");
  row.dataset.imailMailLine = "true";
  row.className = quoted
    ? "imail-mail-quote my-0 min-h-[1.75em] border-l-2 border-[#d4e6de] bg-[#f8fbfa] py-0.5 pl-3 pr-2 text-[#65766f]"
    : "imail-mail-line min-h-[1.75em]";

  if (!value) {
    row.append(document.createElement("br"));
    return row;
  }

  appendLinkifiedText(row, value);
  return row;
}

function renderStructuredText(container: HTMLElement) {
  if (container.querySelector(":scope > [data-imail-mail-line='true']")) return;

  const source = (container.textContent || "").replace(/\r\n?/g, "\n");
  const fragment = document.createDocumentFragment();
  let rendered = 0;

  for (const line of source.split("\n")) {
    const row = buildMailLine(line);
    if (!row) continue;
    fragment.append(row);
    rendered += 1;
  }

  if (!rendered) {
    const empty = document.createElement("div");
    empty.dataset.imailMailLine = "true";
    empty.className = "imail-mail-line min-h-[1.75em]";
    empty.append(document.createElement("br"));
    fragment.append(empty);
  }

  container.replaceChildren(fragment);
  container.dataset.imailStructuredMail = "true";
}

function richContent(target: MessageTarget) {
  const key = target.key;
  const existing = richContentRequests.get(key);
  if (existing) return existing;

  const request = (async (): Promise<RichMessageContent | null> => {
    try {
      const response = await webmail(
        `/messages/${target.uid}/content?folder=${encodeURIComponent(target.folder)}&show_images=false`,
      );
      if (!response.ok) return null;
      const payload = (await response.json()) as RichMessageContent;
      return payload.has_html && payload.body_html?.trim() ? payload : null;
    } catch {
      return null;
    }
  })();

  richContentRequests.set(key, request);
  return request;
}

function visibleDomain(text: string) {
  const match = text.match(/(?:https?:\/\/)?(?:www\.)?([a-z0-9.-]+\.[a-z]{2,})(?:\/|\b)/i);
  return match?.[1]?.toLowerCase().replace(/^www\./, "") || "";
}

function linkRisk(anchor: HTMLAnchorElement) {
  const href = anchor.getAttribute("href") || "";
  if (!/^https?:/i.test(href)) return "";
  try {
    const url = new URL(href);
    const host = url.hostname.toLowerCase().replace(/^www\./, "");
    const shown = visibleDomain(anchor.textContent || "");
    if (url.protocol !== "https:") return `This link uses insecure HTTP and opens ${host}.`;
    if (url.username || url.password) return `This link contains embedded credentials and opens ${host}.`;
    if (host.startsWith("xn--") || host.includes(".xn--")) return `This link uses an internationalized/punycode domain: ${host}.`;
    if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)) return `This link goes directly to an IP address: ${host}.`;
    if (shown && shown !== host && !host.endsWith(`.${shown}`) && !shown.endsWith(`.${host}`)) {
      return `The visible link text mentions ${shown}, but the destination is ${host}.`;
    }
  } catch {
    return "This link has an invalid destination.";
  }
  return "";
}

function hardenRichContent(root: HTMLElement) {
  root.querySelectorAll("script, style, iframe, object, embed, form, svg, link, meta").forEach((node) => node.remove());

  root.querySelectorAll("img").forEach((node) => {
    if (!(node instanceof HTMLImageElement)) return;
    const src = node.getAttribute("src") || "";
    if (/^data:image\/(png|jpeg);base64,[A-Za-z0-9+/]+={0,2}$/.test(src) && src.length <= 683000) {
      node.style.maxWidth = "100%";
      node.style.height = "auto";
      return;
    }
    node.replaceWith(node.alt);
  });

  root.querySelectorAll("a").forEach((node) => {
    if (!(node instanceof HTMLAnchorElement)) return;
    const href = node.getAttribute("href") || "";
    if (!/^(https?:|mailto:)/i.test(href)) {
      node.removeAttribute("href");
      return;
    }
    if (/^https?:/i.test(href)) {
      node.target = "_blank";
      node.rel = "noopener noreferrer nofollow";
      try {
        node.dataset.imailDestination = new URL(href).hostname;
      } catch {
        node.dataset.imailDestination = "";
      }
      const risk = linkRisk(node);
      if (risk) {
        node.dataset.imailLinkRisk = risk;
        node.classList.add("imail-suspicious-link");
        node.title = `Caution: ${risk}`;
        node.addEventListener("click", (event) => {
          if (!window.confirm(`Caution before opening this link:\n\n${risk}\n\nOpen it anyway?`)) {
            event.preventDefault();
            event.stopPropagation();
          }
        });
      } else if (node.dataset.imailDestination) {
        node.title = `Opens ${node.dataset.imailDestination}`;
      }
    }
    node.classList.add("imail-detected-link");
  });
}

function renderRichContent(
  container: HTMLElement,
  target: MessageTarget,
  payload: RichMessageContent,
) {
  if (!payload.body_html?.trim()) return;

  const shell = document.createElement("div");
  shell.dataset.imailRichShell = "true";
  if (payload.remote_images_blocked) {
    const note = document.createElement("div");
    note.className = "imail-image-controls";
    note.textContent = "Remote images blocked for privacy";
    shell.append(note);
  }

  const root = document.createElement("div");
  root.dataset.imailRichRoot = "true";
  root.className = "imail-rich-message " + styles.body;
  root.append(safeFragment(payload.body_html));
  hardenRichContent(root);
  decorateMessage(root);
  shell.append(root);

  container.replaceChildren(shell);
  container.dataset.imailContentKey = target.key;
  container.dataset.imailRichMail = "true";
  container.dataset.imailBlockedImages = String(payload.remote_images_blocked || 0);
  container.dataset.imailImagesShown = "false";
}

async function enhanceContainer(container: HTMLElement) {
  const target = currentMessageTarget();
  if (!target) {
    renderStructuredText(container);
    return;
  }

  if (container.dataset.imailContentKey !== target.key) {
    container.querySelector(":scope > [data-imail-rich-shell]")?.remove();
    container.dataset.imailContentKey = target.key;
    delete container.dataset.imailRichMail;
    delete container.dataset.imailBlockedImages;
    delete container.dataset.imailImagesShown;
  }

  if (container.querySelector(":scope > [data-imail-rich-shell='true']")) return;

  renderStructuredText(container);

  const requestKey = target.key;
  const payload = await richContent(target);
  if (!payload) return;

  const liveTarget = currentMessageTarget();
  if (
    !liveTarget ||
    liveTarget.key !== requestKey ||
    container.dataset.imailContentKey !== requestKey ||
    !document.contains(container)
  ) {
    return;
  }

  renderRichContent(container, target, payload);
}

function enhanceVisibleMail() {
  document.querySelectorAll(INTERNAL_MESSAGE_SELECTOR).forEach((container) => {
    if (container instanceof HTMLElement) void enhanceContainer(container);
  });
}

export function MailLinkEnhancer() {
  useEffect(() => {
    let frame = 0;
    const schedule = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(enhanceVisibleMail);
    };

    schedule();
    const root = document.querySelector(".sourceGmailSkin") || document.body;
    const observer = new MutationObserver(schedule);
    observer.observe(root, { childList: true, subtree: true, characterData: true });

    return () => {
      observer.disconnect();
      window.cancelAnimationFrame(frame);
    };
  }, []);

  return null;
}
