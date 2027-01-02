'use strict';
const statusLine = document.getElementById('status');
const enable = document.getElementById('enable');
const disable = document.getElementById('disable');
let registration, subscription, publicKey, address;

async function request(action) {
  const response = await fetch('/api/v1/webmail/browser-push', {
    method: 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: {'Content-Type': 'application/json', 'X-iMail-Push': '1'},
    body: JSON.stringify({action, endpoint: subscription?.endpoint || '', address})
  });
  if (!response.ok) throw new Error(response.status === 401
    ? 'Sign in to your primary mailbox, then reopen settings.'
    : 'Could not confirm this change. Check browser support and reload.');
  return response.json();
}

function update(active, message) {
  enable.hidden = active;
  disable.hidden = !active && !subscription;
  enable.disabled = disable.disabled = false;
  statusLine.textContent = message;
}

async function init() {
  if (!window.isSecureContext || !('serviceWorker' in navigator) ||
      !('Notification' in window) || !('PushManager' in window)) {
    statusLine.textContent = 'This browser does not offer Web Push here. On iPhone, try opening from the Home Screen.';
    return;
  }
  registration = await navigator.serviceWorker.register('./sw.js');
  if (!registration.active) await navigator.serviceWorker.ready;
  subscription = await registration.pushManager.getSubscription();
  const state = await request('status');
  address = state.address;
  document.getElementById('address').textContent = address;
  const raw = state.public_key.replace(/-/g, '+').replace(/_/g, '/');
  publicKey = Uint8Array.from(atob(raw), c => c.charCodeAt(0));
  update(state.enabled, state.enabled ? 'Background alerts are on.' : 'Background alerts are off for this session.');
}

enable.onclick = async () => {
  enable.disabled = disable.disabled = true;
  try {
    if (await Notification.requestPermission() !== 'granted') {
      update(false, 'Allow notifications in your browser to enable alerts.');
      return;
    }
    if (subscription) {
      await subscription.unsubscribe();
      subscription = null;
    }
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true, applicationServerKey: publicKey
    });
    const state = await request('enable');
    if (!state.enabled) throw new Error('Registration was not confirmed.');
    update(true, 'Background alerts are on.');
  } catch (error) {
    update(false, error.name === 'Error' ? error.message : 'This browser could not enable push. Check its notification settings.');
  }
};

disable.onclick = async () => {
  enable.disabled = disable.disabled = true;
  try {
    if (subscription) {
      await subscription.unsubscribe();
      subscription = null;
    }
    await request('disable');
    update(false, 'Background alerts are off.');
  } catch (error) {
    statusLine.textContent = 'Could not confirm sign-out from push. Reload to check.';
    disable.disabled = false;
  }
};
init().catch(error => { statusLine.textContent = error.message; });
