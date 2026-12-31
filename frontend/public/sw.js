/* HomeGuard AI Service Worker — W3C Web Push (VAPID) + iPhone PWA Deep-Linking */
/* Security rule: NEVER cache /api/*, /storage/*, /api/media/*, or /api/stream/* */

const CACHE_NAME = 'homeguard-shell-v3';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k !== CACHE_NAME)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;

  // Never intercept APIs, SSE streams, uploaded media, or hashed JS/CSS assets
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/storage/') ||
    url.pathname.startsWith('/assets/')
  ) {
    return;
  }

  // Network-first ONLY for HTML navigation / root shell (fallback cache when offline)
  const isNav =
    event.request.mode === 'navigate' ||
    url.pathname === '/' ||
    url.pathname === '/index.html';

  if (isNav) {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok && resp.type === 'basic') {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() => caches.match(event.request).then((hit) => hit || caches.match('/')))
    );
  }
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
      icon: '/icons/icon-192.png?v=3',
      badge: '/icons/icon-192.png?v=3',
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
