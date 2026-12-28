self.addEventListener('push', event => {
  event.waitUntil(self.registration.showNotification('iMail', {
    body: 'New mail in your inbox',
    tag: 'imail-new-mail',
    icon: '/brand/imail-mark.webp'
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const url = new URL('/webmail/mobile/', self.location.origin);
  event.waitUntil((async () => {
    const tabs = await clients.matchAll({type: 'window', includeUncontrolled: true});
    const tab = tabs.find(client => client.url === url.href);
    if (tab) return tab.focus();
    return clients.openWindow(url.href);
  })());
});
