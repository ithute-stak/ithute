'use strict';
const el = id => document.getElementById(id);
const storageKey = 'imail.encrypted.v1';
const encoder = new TextEncoder();
const bytes = n => crypto.getRandomValues(new Uint8Array(n));
const decode = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
function encode(data) {
  let raw = '';
  for (let offset = 0; offset < data.length; offset += 8192) {
    raw += String.fromCharCode(...data.subarray(offset, offset + 8192));
  }
  return btoa(raw);
}

let pending, entries, key, salt, snapshot, timer;
let generation = 0;
let busy = false;
let available = false;
const nonce = location.hash.slice(1);
const receiving = /^[a-zA-Z0-9_-]{32}$/.test(nonce);
if (nonce) history.replaceState(null, '', location.pathname);

function setup() {
  snapshot = localStorage.getItem(storageKey);
  el('clear').hidden = !snapshot;
  el('incoming').hidden = !pending;
  el('access').hidden = !pending && !snapshot;
  el('repeat').hidden = !!snapshot;
  el('confirm').required = !snapshot;
  el('help').textContent = snapshot
    ? 'Enter your library passphrase. All messages saved here share this passphrase.'
    : 'Create a separate passphrase of at least 12 characters. Do not reuse your mailbox password.';
  el('go').textContent = pending ? 'Encrypt and save' : 'Unlock';
  el('go').disabled = busy || (pending && !available);
  el('status').textContent = !available ? 'Offline startup unavailable. Existing copies can still be read here.'
    : !snapshot && !pending ? 'Open a message in iMail and choose Save offline.' : 'Encrypted on this device · Text only';
}

function lock() {
  generation++;
  clearTimeout(timer);
  entries = key = salt = pending = null;
  el('list').replaceChildren();
  el('opened').hidden = true;
  el('access').reset();
  el('search').value = '';
  el('count').textContent = '';
  el('error').textContent = '';
  setup();
}

function touch() {
  clearTimeout(timer);
  if (entries) timer = setTimeout(lock, 120000);
}

async function derive(passphrase, salt) {
  const base = await crypto.subtle.importKey('raw', encoder.encode(passphrase), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({name: 'PBKDF2', hash: 'SHA-256', salt, iterations: 600000},
    base, {name: 'AES-GCM', length: 256}, false, ['encrypt', 'decrypt']);
}

async function persist(rows, epoch) {
  const iv = bytes(12);
  const plain = encoder.encode(JSON.stringify(rows));
  if (rows.length > 30 || plain.length > 1500000) throw new RangeError();
  const encrypted = await crypto.subtle.encrypt({name: 'AES-GCM', iv}, key, plain);
  if (epoch !== generation) return false;
  const record = JSON.stringify({v: 1, salt: encode(salt), iv: encode(iv), ciphertext: encode(new Uint8Array(encrypted))});
  return navigator.locks.request(storageKey, () => {
    if (epoch !== generation) return false;
    if (localStorage.getItem(storageKey) !== snapshot) throw new Error('changed');
    localStorage.setItem(storageKey, record);
    snapshot = record;
    return true;
  });
}

function render() {
  el('access').hidden = el('incoming').hidden = true;
  el('opened').hidden = el('clear').hidden = false;
  el('count').textContent = entries.length + ' of 30 saved';
  const query = el('search').value.trim().toLowerCase();
  const list = el('list');
  list.replaceChildren();
  for (const row of entries) {
    if (![row.subject, row.from, row.text].some(value => value.toLowerCase().includes(query))) continue;
    const details = document.createElement('details');
    const title = document.createElement('summary');
    title.textContent = row.subject || '(No subject)';
    const meta = document.createElement('small');
    meta.textContent = row.from + ' · ' + row.date;
    title.append(meta);
    const body = document.createElement('article');
    body.textContent = row.text;
    const remove = document.createElement('button');
    remove.className = 'danger';
    remove.textContent = 'Remove offline copy';
    remove.onclick = async () => {
      if (busy || !confirm('Remove this copy from this browser?')) return;
      busy = true;
      const next = entries.filter(item => item !== row);
      try {
        if (await persist(next, generation)) {
          entries = next;
          render();
        }
      } catch { el('error').textContent = 'Removal failed. Reload and try again.'; }
      finally { busy = false; }
    };
    details.append(title, body, remove);
    list.append(details);
  }
  touch();
}

el('access').onsubmit = async event => {
  event.preventDefault();
  if (busy || (pending && !available)) return;
  const password = el('pass').value;
  if (password.trim().length < 12 || (!snapshot && password !== el('confirm').value)) {
    el('error').textContent = 'Check the length and make sure both passphrases match.';
    return;
  }
  const epoch = generation;
  busy = true;
  el('go').disabled = true;
  el('access').reset();
  el('error').textContent = '';
  try {
    const saved = snapshot && JSON.parse(snapshot);
    if (saved && saved.v !== 1) throw new Error();
    const localSalt = saved ? decode(saved.salt) : bytes(16);
    const localKey = await derive(password, localSalt);
    const rows = saved ? JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt(
      {name: 'AES-GCM', iv: decode(saved.iv)}, localKey, decode(saved.ciphertext)))) : [];
    if (epoch !== generation) return;
    key = localKey;
    salt = localSalt;
    if (pending) {
      const next = [pending, ...rows.filter(row => JSON.stringify(row) !== JSON.stringify(pending))];
      if (!await persist(next, epoch)) return;
      pending = null;
      entries = next;
      el('status').textContent = 'Saved on this device · Text only';
    } else {
      entries = rows;
    }
    render();
  } catch (error) {
    key = salt = null;
    if (epoch === generation) el('error').textContent = error instanceof RangeError
      ? 'Library limit reached. Remove older copies or choose a smaller message.'
      : 'Unable to open or save. Check your passphrase and browser storage.';
  } finally {
    busy = false;
    el('go').disabled = false;
  }
};

el('clear').onclick = async () => {
  if (busy || !confirm('Erase all saved messages in this browser? This cannot be undone.')) return;
  await navigator.locks.request(storageKey, () => {
    if (localStorage.getItem(storageKey) === snapshot) localStorage.removeItem(storageKey);
    lock();
  });
};
el('lock').onclick = lock;
el('search').oninput = render;
for (const type of ['keydown', 'pointerdown', 'scroll']) addEventListener(type, touch, true);
addEventListener('storage', event => { if (!event.key || event.key === storageKey) lock(); });
addEventListener('pagehide', lock);
document.addEventListener('visibilitychange', () => { if (document.hidden) lock(); });

async function prepare() {
  if (receiving) {
    const channel = new BroadcastChannel('imail-save-' + nonce);
    const timeout = setTimeout(() => {
      channel.close();
      el('error').textContent = 'Transfer expired. Choose Save offline again.';
    }, 15000);
    channel.onmessage = event => {
      clearTimeout(timeout);
      channel.close();
      const data = JSON.parse(event.data);
      if (!data.text.trim() || document.hidden) {
        el('error').textContent = 'No readable text received. Try again in an active tab.';
        return;
      }
      pending = {subject: data.subject, from: data.from, date: data.date, text: data.text};
      setup();
    };
    channel.postMessage('ready');
  }
  try {
    const registration = await navigator.serviceWorker.register('./sw.js');
    if (!registration.active) await navigator.serviceWorker.ready;
    available = !!(crypto.subtle && navigator.locks && await caches.match(location.href));
  } finally {
    setup();
  }
}
prepare().catch(() => { el('status').textContent = 'Check browser storage and offline permissions.'; });
