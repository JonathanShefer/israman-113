/* ISRAMAN 113 home-screen app: shows the morning readiness push sent by the GitHub sync (sync/morning_notify.py) */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'ISRAMAN 113', {
    body: d.body || '', icon: 'img/icon-192.png', badge: 'img/icon-96.png', dir: 'rtl', lang: 'he', tag: 'morning', data: { url: d.url || './' }
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = e.notification.data.url;
  // the morning push opens the coach chat (claude.ai); a link inside the site reuses an open window
  if (!url.startsWith(self.location.origin)) { e.waitUntil(clients.openWindow(url)); return; }
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(l => {
    for (const c of l) if ('focus' in c) return c.focus();
    return clients.openWindow(url);
  }));
});
