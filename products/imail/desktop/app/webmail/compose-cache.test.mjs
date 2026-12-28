import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cacheCompose, clearComposeCache, readComposeCache, recoveryKey } from './compose-cache.ts';

function store() {
  const items = new Map();
  return {
    get length() { return items.size; },
    key: i => [...items.keys()][i],
    getItem: k => items.get(k) ?? null,
    setItem: (k, v) => items.set(k, v),
    removeItem: k => items.delete(k),
  };
}

const key = "mail:a";
const saved = { subject: "opened on PC", draftVersion: { uid: 42, uidvalidity: 10 } };
const edit = { ...saved, subject: "unsaved PC edit" };

test("viewing a saved draft leaves nothing to restore after a mobile send", () => {
  const s = store();
  cacheCompose(s, key, saved, saved, true);
  cacheCompose(s, key, { ...saved }, saved, true);
  assert.equal(s.length, 0);
  assert.deepEqual(readComposeCache(s, key), {});
});
test("legacy snapshots never autofill and survive a blank composer", () => {
  const s = store();
  s.setItem(key, JSON.stringify(saved));
  assert.deepEqual(readComposeCache(s, key), { recovery: key });
  cacheCompose(s, key, {}, null, false);
  assert.deepEqual(readComposeCache(s, key), { recovery: key });
  assert.equal(s.getItem(key), JSON.stringify(saved));
});
test("writing new mail moves a legacy snapshot safely out of the way", () => {
  const s = store();
  s.setItem(key, JSON.stringify(saved));
  cacheCompose(s, key, { subject: "new" }, null, true);
  assert.equal(readComposeCache(s, key).fresh.subject, "new");
  assert.equal(s.getItem(recoveryKey(key, saved)), JSON.stringify(saved));
});
test("edits survive independently of new mail and other accounts", () => {
  const s = store();
  const fresh = { subject: "local only" };
  cacheCompose(s, key, fresh, null, true);
  cacheCompose(s, key, edit, saved, true);
  assert.deepEqual(readComposeCache(s, key), { fresh });
  clearComposeCache(s, key, fresh);
  assert.deepEqual(readComposeCache(s, "mail:b"), {});
  assert.equal(s.getItem(readComposeCache(s, key).recovery), JSON.stringify(edit));
  clearComposeCache(s, key, edit);
  assert.equal(s.length, 0);
});
test("reuse of the same UID in another mailbox generation cannot clear edits", () => {
  const s = store();
  cacheCompose(s, key, edit, saved, true);
  clearComposeCache(s, key, { draftVersion: { uid: 42, uidvalidity: 11 } });
  assert.equal(s.getItem(recoveryKey(key, edit)), JSON.stringify(edit));
});
test("pending send remains hidden and intact while Compose is blank", () => {
  const s = store();
  const raw = JSON.stringify({ pendingId: "job", compose: saved });
  s.setItem(key, raw);
  cacheCompose(s, key, saved, null, true);
  cacheCompose(s, key, {}, null, false);
  assert.deepEqual(readComposeCache(s, key), {});
  assert.equal(s.getItem(key), raw);
});
