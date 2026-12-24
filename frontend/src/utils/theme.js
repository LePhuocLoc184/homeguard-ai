const THEME_STORAGE_KEY = 'hg_theme_mode';
const VALID_PREFS = new Set(['light', 'dark', 'system']);

export function getStoredThemePreference() {
  try {
    const raw = localStorage.getItem(THEME_STORAGE_KEY);
    return VALID_PREFS.has(raw) ? raw : 'light';
  } catch {
    return 'light';
  }
}

export function resolveTheme(pref) {
  if (pref === 'dark') return 'dark';
  if (pref === 'system') {
    const prefersDark =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-color-scheme: dark)').matches;
    return prefersDark ? 'dark' : 'light';
  }
  return 'light';
}

export function applyThemePreference(pref) {
  const safePref = VALID_PREFS.has(pref) ? pref : 'light';
  const resolved = resolveTheme(safePref);
  const isDark = resolved === 'dark';

  if (typeof document !== 'undefined') {
    const root = document.documentElement;
    root.classList.toggle('dark', isDark);
    root.dataset.theme = resolved;
    root.style.colorScheme = resolved;

    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', isDark ? '#0A0A0B' : '#FFFFFF');
    }
  }

  try {
    localStorage.setItem(THEME_STORAGE_KEY, safePref);
  } catch {
    // ignore storage errors
  }

  return resolved;
}

export function subscribeSystemThemeChange(callback) {
  if (typeof window === 'undefined' || !window.matchMedia) return () => {};
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onChange = () => callback(mq.matches ? 'dark' : 'light');
  mq.addEventListener('change', onChange);
  return () => mq.removeEventListener('change', onChange);
}
