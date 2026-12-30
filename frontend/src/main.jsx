import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './index.css';

if (typeof window !== 'undefined') {
  window.addEventListener('vite:preloadError', (event) => {
    const key = 'hg_preload_reload_at';
    const now = Date.now();
    let last = 0;
    try {
      last = Number(sessionStorage.getItem(key) || 0);
    } catch {
      last = 0;
    }
    if (!last || now - last > 15000) {
      try {
        sessionStorage.setItem(key, String(now));
      } catch {
        // ignore storage quota errors
      }
      if (event && typeof event.preventDefault === 'function') {
        event.preventDefault();
      }
      window.location.reload();
    }
  });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker
        .register('/sw.js', { scope: '/' })
        .catch(() => {
          // Ignore gracefully on insecure HTTP dev contexts where SW is blocked
        });
    });
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
