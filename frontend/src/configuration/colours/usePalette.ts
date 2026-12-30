import { useMemo, useSyncExternalStore } from 'react';
import { useUserAccountStore } from '../../stores/UserAccountStore';
import { parsePalette, type Palette } from '../../functions/themes';

const changed = 'channelvault-theme';
function subscribe(refresh: () => void) {
  window.addEventListener(changed, refresh);
  window.addEventListener('storage', refresh);
  return () => {
    window.removeEventListener(changed, refresh);
    window.removeEventListener('storage', refresh);
  };
}

export default function usePalette() {
  const id = useUserAccountStore(s => s.userAccount?.id);
  const key = id == null ? null : 'channelvault.theme.' + id;
  const raw = useSyncExternalStore(subscribe, () => {
    try {
      return key && localStorage.getItem(key);
    } catch {
      return null;
    }
  });
  const palette = useMemo(() => {
    try {
      return raw ? parsePalette(raw) : null;
    } catch {
      return null;
    }
  }, [raw]);
  function store(value: Palette | null) {
    if (!key) throw Error('Sign in to import a theme.');
    if (value) localStorage.setItem(key, JSON.stringify(value));
    else localStorage.removeItem(key);
    window.dispatchEvent(new Event(changed));
  }
  return { palette, store };
}
