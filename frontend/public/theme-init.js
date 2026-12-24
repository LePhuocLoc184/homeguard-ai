/* HomeGuard AI Pre-Paint Theme Initializer (CSP script-src 'self' safe, zero FOUC) */
(function () {
  try {
    var root = document.documentElement;
    root.classList.add('theme-loading');

    var pref = localStorage.getItem('hg_theme_mode') || 'light';
    if (pref !== 'light' && pref !== 'dark' && pref !== 'system') {
      pref = 'light';
    }

    var systemDark =
      window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    var resolved = pref === 'system' ? (systemDark ? 'dark' : 'light') : pref;
    var isDark = resolved === 'dark';

    root.classList.toggle('dark', isDark);
    root.setAttribute('data-theme', resolved);
    root.style.colorScheme = resolved;

    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', isDark ? '#0A0A0B' : '#FFFFFF');
    }

    requestAnimationFrame(function () {
      root.classList.remove('theme-loading');
    });
  } catch (e) {
    // Ignore storage access failures cleanly
  }
})();
