import { useState } from 'react';

// Each instance is scoped to the signed-in user for its lifetime.
export default function useLocalPreference(user: number, key: string, fallback: boolean) {
  const storageKey = `channelvault:${user}:${key}`;
  const [value, setValue] = useState(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      return saved === null ? fallback : saved === 'true';
    } catch {
      return fallback;
    }
  });
  function save(next: boolean) {
    setValue(next);
    try {
      localStorage.setItem(storageKey, String(next));
    } catch {
      // Storage may be disabled. Keep the current view usable.
    }
  }
  return [value, save] as const;
}
