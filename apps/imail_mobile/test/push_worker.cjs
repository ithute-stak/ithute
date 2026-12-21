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
