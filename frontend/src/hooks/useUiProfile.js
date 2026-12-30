import { useState, useEffect, useCallback } from 'react';

const PROFILE_STORAGE_KEY = 'hg_ui_profile';
const FONT_SCALE_STORAGE_KEY = 'hg_font_scale';

const VALID_SCALES = ['normal', 'large', 'xlarge'];

function readStoredProfile(userRole) {
  try {
    const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
    if (userRole && userRole !== 'admin') return 'family';
    if (raw === 'family' || raw === 'admin') return raw;
  } catch {
    // ignore
  }
  return userRole === 'admin' ? 'admin' : 'family';
}

function readStoredFontScale() {
  try {
    const raw = localStorage.getItem(FONT_SCALE_STORAGE_KEY);
    return VALID_SCALES.includes(raw) ? raw : 'normal';
  } catch {
    return 'normal';
  }
}

export default function useUiProfile(userRole) {
  const [uiProfile, setUiProfileState] = useState(() => readStoredProfile(userRole));
  const [fontScale, setFontScaleState] = useState(readStoredFontScale);

  // Sync default when auth role resolves
  useEffect(() => {
    if (!userRole) return;
    if (userRole !== 'admin') {
      setUiProfileState('family');
      return;
    }
    try {
      const saved = localStorage.getItem(PROFILE_STORAGE_KEY);
      if (saved === 'family' || saved === 'admin') {
        setUiProfileState(saved);
      } else {
        setUiProfileState('admin');
      }
    } catch {
      setUiProfileState('admin');
    }
  }, [userRole]);

  // Apply root attributes cleanly for CSS typography & elderly touch targets
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const root = document.documentElement;
    root.dataset.uiProfile = uiProfile;
    root.dataset.fontScale = fontScale;
  }, [uiProfile, fontScale]);

  const setUiProfile = useCallback(
    (next) => {
      const safe = next === 'admin' && userRole === 'admin' ? 'admin' : 'family';
      setUiProfileState(safe);
      try {
        localStorage.setItem(PROFILE_STORAGE_KEY, safe);
      } catch {
        // ignore
      }
    },
    [userRole]
  );

  const setFontScale = useCallback((next) => {
    const safe = VALID_SCALES.includes(next) ? next : 'normal';
    setFontScaleState(safe);
    try {
      localStorage.setItem(FONT_SCALE_STORAGE_KEY, safe);
    } catch {
      // ignore
    }
  }, []);

  const cycleFontScale = useCallback(() => {
    const idx = VALID_SCALES.indexOf(fontScale);
    const next = VALID_SCALES[(idx + 1) % VALID_SCALES.length];
    setFontScale(next);
  }, [fontScale, setFontScale]);

  const toggleFontScale = useCallback(() => {
    cycleFontScale();
  }, [cycleFontScale]);

  return {
    uiProfile,
    setUiProfile,
    isFamilyMode: uiProfile === 'family',
    fontScale,
    setFontScale,
    cycleFontScale,
    toggleFontScale,
  };
}
