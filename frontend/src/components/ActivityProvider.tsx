import { useState, useEffect, useRef, useCallback, type ReactNode } from 'react';
import loadNotifications, { type NotificationResponseType } from '../api/loader/loadNotifications';
import { ActivityContext } from './activityContext';

export default function ActivityProvider({ children }: { children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [notices, setNotices] = useState<NotificationResponseType>();
  const [stale, setStale] = useState(false);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(n => n + 1), []);
  // Poll once for the shell. Route changes reuse the last good response.
  useEffect(() => {
    let timer: number;
    let disposed = false;
    let attempts = 0;
    async function poll() {
      let delay = 5000;
      try {
        const { data } = await loadNotifications('all');
        if (disposed) return;
        if (!Array.isArray(data)) throw Error();
        setNotices(data);
        setStale(false);
        if (data.length || (revision && attempts++ < 5)) delay = 1000;
      } catch {
        if (!disposed) setStale(true);
      }
      if (!disposed) timer = window.setTimeout(poll, document.hidden ? 15000 : delay);
    }
    const resume = () => {
      if (!document.hidden) refresh();
    };
    document.addEventListener('visibilitychange', resume);
    timer = window.setTimeout(poll, revision ? 300 : 0);
    return () => {
      disposed = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
    };
  }, [revision, refresh]);
  return (
    <ActivityContext.Provider
      value={{
        notices,
        stale,
        refresh,
        dialog,
        open: () => dialog.current?.showModal(),
        close: () => dialog.current?.close(),
      }}
    >
      {children}
    </ActivityContext.Provider>
  );
}
