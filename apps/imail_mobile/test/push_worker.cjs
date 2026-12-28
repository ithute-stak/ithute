const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const handlers = {};
let notice, destination, pending;
const clients = {
  matchAll: async () => [],
  openWindow: async url => { destination = url; }
};
const self = {
  location: {origin: 'https://example.test'},
  addEventListener: (name, handler) => { handlers[name] = handler; },
  registration: {showNotification: async (title, options) => { notice = {title, ...options}; }}
};
vm.runInNewContext(fs.readFileSync('web/alerts/sw.js', 'utf8'), {clients, self, URL});
const waitUntil = work => { pending = work; };
async function test() {
  handlers.push({waitUntil, data: {subject: 'Private subject'}});
  await pending;
  assert.equal(notice.title, 'iMail');
  assert.equal(notice.body, 'New mail in your inbox');
  assert.ok(!JSON.stringify(notice).includes('Private subject'));
  handlers.notificationclick({waitUntil, notification: {close() {}}});
  await pending;
  assert.equal(destination, 'https://example.test/webmail/mobile/');
  clients.matchAll = async () => [{url: destination, focus: () => { destination = 'focused'; }}];
  handlers.notificationclick({waitUntil, notification: {close() {}}});
  await pending;
  assert.equal(destination, 'focused');
}
test().catch(error => { console.error(error); process.exitCode = 1; });

// Exercise the settings UI without creating a real browser push subscription.
async function preferences() {
  const elements = {status: {}, address: {}, enable: {}, disable: {}};
  const address = 'primary@example.invalid';
  const endpoint = 'https://example.invalid/subscription';
  const actions = [];
  let allowed = false, unsubscribed = false;
  const Notification = {requestPermission: async () => allowed ? 'granted' : 'denied'};
  const registration = {
    active: true,
    pushManager: {
      getSubscription: async () => null,
      subscribe: async options => {
        assert.equal(options.userVisibleOnly, true);
        assert.deepEqual([...options.applicationServerKey], [1, 2, 3]);
        return {endpoint, unsubscribe: async () => { unsubscribed = true; }};
      }
    }
  };
  const context = {
    atob, Notification,
    window: {Notification, PushManager: {}, isSecureContext: true},
    document: {getElementById: id => elements[id]},
    navigator: {serviceWorker: {register: async url => {
      assert.equal(url, './sw.js');
      return registration;
    }}},
    fetch: async (url, options) => {
      assert.equal(url, '/api/v1/webmail/browser-push');
      assert.equal(options.credentials, 'same-origin');
      assert.equal(options.cache, 'no-store');
      assert.equal(options.headers['X-iMail-Push'], '1');
      const body = JSON.parse(options.body);
      actions.push(body);
      return {ok: true, json: async () => ({
        address, public_key: 'AQID', enabled: body.action === 'enable'
      })};
    }
  };
  await vm.runInNewContext(fs.readFileSync('web/alerts/settings.js', 'utf8'), context);
  assert.equal(elements.address.textContent, address);
  await elements.enable.onclick();
  assert.equal(actions.length, 1);
  assert.match(elements.status.textContent, /Allow notifications/);
  allowed = true;
  await elements.enable.onclick();
  assert.equal(elements.disable.hidden, false);
  await elements.disable.onclick();
  assert.equal(unsubscribed, true);
  assert.equal(elements.enable.hidden, false);
  assert.deepEqual(actions, [
    {action: 'status', endpoint: ''},
    {action: 'enable', endpoint, address},
    {action: 'disable', endpoint: '', address}
  ]);
}
preferences().catch(error => { console.error(error); process.exitCode = 1; });
