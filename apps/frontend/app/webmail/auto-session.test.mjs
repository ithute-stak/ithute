import { test } from 'node:test';
import assert from 'node:assert/strict';
import { webmail } from './mail-types.ts';

const credentials = { address: 'test@example.com', password: 'mock-only' };
const options = { method: 'POST', body: JSON.stringify(credentials) };

for (const [status, expected] of [
  [200, '/webmail/external'], [204, null], [401, '/webmail/external#password'],
  [422, '/webmail/external#manual'], [429, null], [503, null],
]) {
  test('sign-in routing for HTTP ' + status, async (t) => {
    const paths = [], stored = [], destinations = [];
    globalThis.window = { location: { assign: url => destinations.push(url) } };
    globalThis.sessionStorage = { setItem: (...args) => stored.push(args) };
    t.after(() => { delete globalThis.window; delete globalThis.sessionStorage; });
    t.mock.method(globalThis, 'fetch', async (url, init) => {
      paths.push(new URL(url).pathname.split('/').pop());
      assert.deepEqual(JSON.parse(init.body), credentials);
      return new Response(null, {
        status: paths.length === 1 ? status : 200,
        headers: [401, 422].includes(status) ? { 'X-iMail-Setup': 'manual' } : {},
      });
    });
    await webmail('/session', options);
    assert.deepEqual(paths, status === 204 ? ['auto-session', 'session'] : ['auto-session']);
    assert.deepEqual(destinations, expected ? [expected] : []);
    assert.deepEqual(stored, [401, 422].includes(status) ? [['imail.setup.address', credentials.address]] : []);
  });
}
