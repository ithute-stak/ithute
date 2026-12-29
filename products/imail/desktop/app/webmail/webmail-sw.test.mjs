import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const source = readFileSync(new URL('../../public/webmail-sw.js', import.meta.url), 'utf8');
const origin = 'https://mail.example.test';

function fixture() {
  const notices = [];
  const listeners = new Map();
  const self = {
    location: { origin },
    registration: {
      async showNotification(title, options) {
        notices.push({ title, ...options });
      },
    },
    addEventListener(name, handler) { listeners.set(name, handler); },
  };
  runInNewContext(source, { self });
  return {
    notices,
    async deliver(sender, data) {
      const tasks = [];
      listeners.get('message')({ origin: sender, data, waitUntil(task) { tasks.push(task); } });
      await Promise.all(tasks);
    },
  };
}

test('notifications require the exact iMail origin and expected message type', async () => {
  const { notices, deliver } = fixture();
  for (const sender of [undefined, '', 'null', 'http://mail.example.test',
                        origin + ':8443', origin + '.invalid']) {
    await deliver(sender, { type: 'IMAIL_NOTIFICATION' });
  }
  await deliver(origin, null);
  await deliver(origin, { type: 'OTHER' });
  assert.equal(notices.length, 0);
});

test('local activity keeps the bounded text and fixed mailbox destination', async () => {
  const { notices, deliver } = fixture();
  await deliver(origin, {
    type: 'IMAIL_NOTIFICATION', title: 'a'.repeat(150), body: 'b'.repeat(300),
    url: 'https://other.invalid',
  });
  assert.equal(notices.length, 1);
  assert.equal(notices[0].title, 'a'.repeat(120));
  assert.equal(notices[0].body, 'b'.repeat(240));
  assert.equal(notices[0].data.url, '/webmail/unified');
});
