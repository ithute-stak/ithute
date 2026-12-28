import type { ComposeState } from "./mail-types";

// A server UID can disappear after a send or a replacement on another device.
// Keep browser-only edits recoverable, but never treat them as new mail.
export function recoveryKey(key: string, draft: ComposeState) {
  const version = draft.draftVersion;
  return version ? `${key}:edit:${version.uidvalidity}:${version.uid}` : key;
}

export function readComposeCache(storage: Storage, key: string) {
  const raw = storage.getItem(key);
  const local = raw && JSON.parse(raw);
  if (local && !local.pendingId) {
    if (!local.draftVersion) return { fresh: local as ComposeState };
    // Older clients cached even untouched server drafts here. We cannot
    // distinguish these from edits, so offer recovery only on explicit request.
    const candidate = recoveryKey(key, local);
    return { recovery: storage.getItem(candidate) ? candidate : key };
  }
  for (let i = 0; i < storage.length; i++) {
    const candidate = storage.key(i);
    if (candidate?.startsWith(key + ":edit:")) return { recovery: candidate };
  }
  return {};
}

export function cacheCompose(storage: Storage, key: string, draft: ComposeState, original: ComposeState | null, populated: boolean) {
  if (draft === original || (original && JSON.stringify(draft) === JSON.stringify(original))) return;
  const existing = JSON.parse(storage.getItem(key) || "null");
  if (existing?.pendingId && (!populated || JSON.stringify(existing.compose) === JSON.stringify(draft))) return;
  const target = recoveryKey(key, draft);
  if (existing?.draftVersion && target === key) {
    // Keep the recovery button valid while an empty Compose is open.
    if (!populated) return;
    const legacyKey = recoveryKey(key, existing);
    if (!storage.getItem(legacyKey)) storage.setItem(legacyKey, JSON.stringify(existing));
    storage.removeItem(key);
  }
  if (populated) storage.setItem(target, JSON.stringify(draft));
  else storage.removeItem(target);
}

export function clearComposeCache(storage: Storage, key: string, draft: ComposeState) {
  const target = recoveryKey(key, draft);
  const local = JSON.parse(storage.getItem(key) || "null");
  if (local?.draftVersion && recoveryKey(key, local) === target) storage.removeItem(key);
  if (target !== key || (!local?.pendingId && !local?.draftVersion)) storage.removeItem(target);
}
