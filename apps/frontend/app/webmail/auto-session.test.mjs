import { test } from 'node:test';
import assert from 'node:assert/strict';
import { webmail } from './mail-types.ts';

const credentials = { address: 'test@example.com', password: 'mock-only' };
const options = { method: 'POST', body: JSON.stringify(credentials) };

for (const [status, expected] of [
  [200, '/webmail/mobile/?external=1'], [204, null], [401, '/webmail/external#password'],
  [422, '/webmail/external#manual'], [429, null], [503, null],
]) {
  test('sign-in routing for HTTP ' + status, async (t) => {
    const paths = [], stored = [], destinations = [];
    globalThis.window = { location: { replace: url => destinations.push(url), assign: url => destinations.push(url) } };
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

test('restored external session opens Flutter after hosted session misses', async (t) => {
  const destinations = [];
  globalThis.window = { location: { replace: url => destinations.push(url) } };
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, 'fetch', async url => new Response(null, {
    status: url.endsWith('/external/session') ? 200 : 401,
  }));
  await webmail('/session');
  assert.deepEqual(destinations, ['/webmail/mobile/?external=1']);
});

import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

for (const mobile of [false, true]) {
  test((mobile ? 'Flutter' : 'PC') + ' quick login hands external sessions to Flutter', async () => {
    const script = readFileSync(new URL(mobile ? '../../../imail_mobile/web/fast-start.js' :
      '../../fast-start.js', import.meta.url), 'utf8');
    const paths = [], destinations = [];
    const form = { elements: [{value:'test@example.com'}, {value:'mock-only'}, {parentElement:{}}, {}] };
    const dialog = {open:true, showModal() {}};
    const root = {querySelector: key => ({form, dialog}[key] ?? {parentElement:{}})};
    const host = {attachShadow: () => root};
    const context = {
      document: {getElementById: id => id === 'startup' ? mobile : host},
      window: {addEventListener() {}}, setTimeout() {}, URLSearchParams, AbortSignal,
      location: {search:'', replace: url => destinations.push(url)},
      fetch: async url => {
        paths.push(url.split('?')[0]);
        return new Response(null, {status: url.endsWith('auto-session') ? 200 : 401});
      },
    };
    runInNewContext(script, context);
    await form.onsubmit({preventDefault() {}});
    assert.deepEqual(paths, ['/api/v1/webmail/messages', '/api/v1/webmail/external/auto-session']);
    assert.deepEqual(destinations, ['/webmail/mobile/?external=1']);
    if (mobile) {
      context.location.search = '?external=1';
      runInNewContext(script, context);
      assert.equal(paths.at(-1), '/api/v1/webmail/external/messages');
    }
  });
}
