/* HomeGuard AI Service Worker — W3C Web Push (VAPID) + iPhone PWA Deep-Linking */
/* Security rule: NEVER cache /api/*, /storage/*, /api/media/*, or /api/stream/* */

self.addEventListener('install', (event) => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/storage/')
  ) {
    return;
  }
  // Network-first passthrough (avoid stale JS/CSS chunks)
});

self.addEventListener('push', (event) => {
  let payload = {
    title: 'HomeGuard AI',
    body: 'Có thông báo mới từ hệ thống an ninh.',
    deep_link: '/?open=notifications',
    unread_count: 1,
    tag: 'homeguard-alert',
    renotify: false,
  };

  if (event.data) {
    try {
      const parsed = event.data.json();
      if (parsed && typeof parsed === 'object') {
        payload = { ...payload, ...parsed };
      }
    } catch (_) {
      try {
        const txt = event.data.text();
        if (txt) payload.body = txt;
      } catch (_) {}
    }
  }

  const updateBadge = async () => {
    try {
      const count = Number(payload.unread_count || 0);
      if (self.navigator && typeof self.navigator.setAppBadge === 'function') {
        if (count > 0) {
          await self.navigator.setAppBadge(count);
        } else if (typeof self.navigator.clearAppBadge === 'function') {
          await self.navigator.clearAppBadge();
        }
      }
    } catch (_) {}
  };

  const showNotif = self.registration.showNotification(
    payload.title || 'HomeGuard AI',
    {
      body: payload.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      tag: payload.tag || 'homeguard-alert',
      renotify: Boolean(payload.renotify),
      silent: !payload.sound_enabled && !payload.renotify,
      data: {
        deep_link: payload.deep_link || '/?open=notifications',
        notification_id: payload.notification_id || null,
        event_id: payload.event_id || null,
      },
    }
  );

  event.waitUntil(Promise.all([showNotif, updateBadge()]));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const deepLink = data.deep_link || '/?open=notifications';
  const targetUrl = new URL(deepLink, self.location.origin).href;

  event.waitUntil(
    self.clients
      .matchAll({ type: 'window', includeUncontrolled: true })
      .then((clientList) => {
        for (const client of clientList) {
          if (client.url.startsWith(self.location.origin) && 'focus' in client) {
            client.postMessage({
              type: 'HG_OPEN_DEEP_LINK',
              deep_link: deepLink,
              notification_id: data.notification_id || null,
              event_id: data.event_id || null,
            });
            return client.focus();
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow(targetUrl);
        }
        return undefined;
      })
  );
});
