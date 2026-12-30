import { useState, useEffect, useCallback } from 'react';

const PROFILE_STORAGE_KEY = 'hg_ui_profile';
const FONT_SCALE_STORAGE_KEY = 'hg_font_scale';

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
    return raw === 'large' ? 'large' : 'normal';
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
    const safe = next === 'large' ? 'large' : 'normal';
    setFontScaleState(safe);
    try {
      localStorage.setItem(FONT_SCALE_STORAGE_KEY, safe);
    } catch {
      // ignore
    }
  }, []);

  const toggleFontScale = useCallback(() => {
    setFontScale(fontScale === 'large' ? 'normal' : 'large');
  }, [fontScale, setFontScale]);

  return {
    uiProfile,
    setUiProfile,
    isFamilyMode: uiProfile === 'family',
    fontScale,
    setFontScale,
    toggleFontScale,
  };
}
