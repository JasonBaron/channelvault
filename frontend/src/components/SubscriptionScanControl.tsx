import { useEffect, useState } from 'react';
import updateTaskByName from '../api/actions/updateTaskByName';
import APIClient from '../functions/APIClient';
import VaultIcon from './VaultIcon';

const endpoint = '/api/task/subscription-scan/';
type Scan = {
  phase: 'idle' | 'queued' | 'running' | 'pausing' | 'paused';
  completed?: number;
  job?: string;
};
const labels = {
  idle: 'Rescan subscriptions',
  running: 'Pause scan',
  pausing: 'Pausing scan…',
  paused: 'Resume scan',
  queued: 'Resuming scan…',
};

export default function SubscriptionScanControl({
  pending,
  onStart,
}: {
  pending: boolean;
  onStart: () => void;
}) {
  const [scan, setScan] = useState<Scan>({ phase: 'idle' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (busy) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const { data } = await APIClient<Scan>(endpoint);
        if (!stopped && data?.phase) setScan(data);
      } catch {
        // Keep the last known state. Commands also check the job on the server.
      }
      if (!stopped) timer = setTimeout(refresh, 4000);
    }
    void refresh();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [busy, pending]);

  async function control() {
    setBusy(true);
    setError('');
    try {
      if (scan.phase === 'idle') {
        const result = await updateTaskByName('update_subscribed');
        if (result.status >= 400 || result.error) throw new Error();
        onStart();
      } else {
        const action = scan.phase === 'paused' ? 'resume' : 'pause';
        const result = await APIClient<Scan>(endpoint, {
          method: 'POST',
          body: { action, job: scan.job },
        });
        if (!result.data?.phase) throw new Error();
        setScan(result.data);
        if (result.status === 409) setError('Scan status changed. Check the current action.');
      }
    } catch {
      setError('Could not update the scan. Try again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        id="rescan-icon"
        aria-busy={busy || pending}
        disabled={busy || scan.phase === 'pausing' || scan.phase === 'queued'}
        onClick={control}
      >
        <VaultIcon name="refresh" />
        {labels[scan.phase]}
      </button>
      {scan.phase !== 'idle' && (
        <span role="status">
          {scan.phase === 'pausing'
            ? 'Finishing the current item.'
            : `${scan.completed} sources checked.`}{' '}
          Video downloads follow your schedule.
        </span>
      )}
      {error && <span role="alert">{error}</span>}
    </>
  );
}
