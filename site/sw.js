/* ISRAMAN 113 home-screen app: shows the pushes sent by the GitHub sync (sync/morning_notify.py, sync/post_notify.py) */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || 'ISRAMAN 113', {
    body: d.body || '', icon: 'img/icon-192.png', badge: 'img/icon-96.png', dir: 'rtl', lang: 'he',
    tag: d.tag || 'morning', data: { url: d.url || './' }
  }));
});
// a tap opens the app at the push's link (a session: ?s=YYYY-MM-DD_HH_SP#sessions); links outside the site open the site itself,
// because an iPhone home-screen app cannot open another site from a notification.
// iPhone: WindowClient.navigate is missing and openWindow may open the start page, so the link is also saved
// (Cache Storage "push-link") and sent as a message; the page takes it on load, on coming to the front, or on the message.
self.addEventListener('notificationclick', e => {
  e.notification.close();
  let url = (e.notification.data && e.notification.data.url) || './';
  if (!url.startsWith(self.location.origin)) url = new URL('./', self.registration.scope).href;
  e.waitUntil((async () => {
    try { const c = await caches.open('push-link'); await c.put('pending', new Response(JSON.stringify({ url, t: Date.now() }))); } catch (_) {}
    const l = await clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of l) {
      if (!('focus' in c)) continue;
      try { c.postMessage({ pushLink: url }); } catch (_) {}
      return c.focus();
    }
    return clients.openWindow(url);
  })());
});
