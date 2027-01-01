import { HelpLink } from './HelpLink';
import { useEffect, useState } from 'react';
import APIClient from '../functions/APIClient';
import useIsAdmin from '../functions/useIsAdmin';
import TakeoutPreview from './TakeoutPreview';

type Flags = Record<string, { label: string; enabled: boolean }>;
const endpoint = '/api/appsettings/features/';

function useFlags() {
  const admin = useIsAdmin();
  const [flags, setFlags] = useState<Flags>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!admin) return;
    let active = true;
    APIClient<Flags>(endpoint, { cache: 'no-store' })
      .then(res => {
        if (!active) return;
        if (res.status === 200 && res.data) setFlags(res.data);
        else setFailed(true);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [admin]);
  return { admin, flags, setFlags, failed };
}

export function ExperimentalSettings() {
  const { admin, flags, setFlags, failed } = useFlags();
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  if (!admin) return null;

  async function save(key: string, enabled: boolean) {
    setSaving(true);
    setMessage('Saving…');
    try {
      const res = await APIClient<Flags>(endpoint, { method: 'PATCH', body: { key, enabled } });
      if (res.status !== 200 || res.data?.[key]?.enabled !== enabled) throw Error();
      setFlags(res.data);
      setMessage(
        !enabled
          ? 'Disabled.'
          : key === 'takeout_preview'
            ? 'Available in Settings › Actions.'
            : 'Enabled in Processing. Waiting trials can resume.',
      );
    } catch {
      setMessage('Could not confirm the change. Reload before retrying.');
    } finally {
      setSaving(false);
    }
  }
  return (
    <details className="settings-group">
      <summary>Experimental features</summary>
      <HelpLink topic="application" section="snapshots-and-experimental-features">
        Experimental features help
      </HelpLink>
      {failed && <p role="alert">Could not load experimental features.</p>}
      {flags &&
        Object.entries(flags).map(([key, flag]) => (
          <label
            key={key}
            style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '14px 0' }}
          >
            <input
              type="checkbox"
              role="switch"
              checked={flag.enabled}
              disabled={saving}
              onChange={e => void save(key, e.currentTarget.checked)}
            />
            <span>
              {flag.label}
              {key === 'compression_trials' && (
                <small style={{ display: 'block' }}>
                  Off pauses waiting trials. Active samples can finish. Originals stay unchanged.
                </small>
              )}
            </span>
          </label>
        ))}
      <small role="status">{message || 'Applies to all administrators.'}</small>
    </details>
  );
}

export function ExperimentalActions() {
  const { admin, flags } = useFlags();
  if (!admin || flags?.takeout_preview?.enabled !== true) return null;
  return (
    <details className="settings-group">
      <summary>Compare YouTube history and playlists</summary>
      <HelpLink topic="actions" section="takeout-preview">
        Takeout help
      </HelpLink>
      <TakeoutPreview
        load={async () => {
          const res = await APIClient<{ states: Record<string, string> }>('/api/stats/takeout/', {
            cache: 'no-store',
          });
          if (res.status !== 200 || !res.data?.states)
            throw Error('Preview unavailable. Check experimental features.');
          return res.data.states;
        }}
      />
    </details>
  );
}
