import { useState } from 'react';
import APIClient from '../functions/APIClient';
import { useAppSettingsStore } from '../stores/AppSettingsStore';

type Preview = {
  channel: string;
  comments: number;
  records: number;
  videos: number;
  token: string;
};

function Purge({
  id,
  disabled,
  busy,
  setBusy,
}: {
  id: string;
  disabled: boolean;
  busy: boolean;
  setBusy: (value: boolean) => void;
}) {
  const [preview, setPreview] = useState<Preview>();
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function run(token?: string) {
    setBusy(true);
    setPreview(undefined);
    setError('');
    setMessage(token ? 'Purging indexed comments…' : 'Checking indexed comments…');
    try {
      const response = await APIClient<Preview>('/api/channel/' + id + '/comments/', {
        method: 'POST',
        body: token ? { action: 'purge', token } : { action: 'preview' },
      });
      const data = response.data;
      if (response.status !== 200 || !data || response.error)
        throw Error(response.error?.error || 'Could not verify the index. Preview again.');
      if (token) {
        setMessage(
          'Removed ' +
            data.comments.toLocaleString() +
            ' indexed comments for ' +
            data.channel +
            '. Cleared ' +
            data.videos.toLocaleString() +
            ' video comment counts.',
        );
      } else if (!data.records && !data.videos) {
        setMessage('No indexed comments or video counts to clear for ' + data.channel + '.');
      } else if (data.token) {
        setMessage('');
        setPreview(data);
      } else throw Error('Preview unavailable. Try again.');
    } catch (err) {
      setMessage('');
      setError((err as { message?: string })?.message || 'Request failed. Preview again.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h3>Existing comments</h3>
      <p>
        Purging removes comments and counts from the local index only. Videos, embedded metadata,
        backups and YouTube are unchanged.
      </p>
      {!disabled && (
        <p>Indexing can bring comments back. To keep them out, save Off before purging.</p>
      )}
      {preview ? (
        <div role="group" aria-label="Confirm comment purge">
          <p role="alert">
            <strong>{preview.channel}</strong> · Permanently remove{' '}
            {preview.comments.toLocaleString()} comments across {preview.records.toLocaleString()}{' '}
            records and clear comment counts on {preview.videos.toLocaleString()} videos?
          </p>
          <div className="cvp-actions">
            <button type="button" onClick={() => setPreview(undefined)}>
              Cancel purge
            </button>
            <button type="button" className="cvp-purge" onClick={() => run(preview.token)}>
              Purge indexed comments
            </button>
          </div>
        </div>
      ) : (
        <button type="button" disabled={busy} onClick={() => run()}>
          Preview purge
        </button>
      )}
      <div role="status">{message}</div>
      {error && <p role="alert">{error}</p>}
    </>
  );
}

export default function ChannelComments({
  id,
  value,
  saved,
  change,
  busy,
  setBusy,
}: {
  id: string;
  value: number | null;
  saved: number | null;
  change: (value: number | null) => void;
  busy: boolean;
  setBusy: (value: boolean) => void;
}) {
  const global = useAppSettingsStore(s => s.appSettingsConfig.downloads?.comment_max);
  const mode = value === null ? 'inherit' : value === 0 ? 'off' : 'custom';
  return (
    <>
      <div className="cvp-row">
        <label>
          Comment indexing
          <select
            value={mode}
            onChange={e =>
              change(e.target.value === 'inherit' ? null : e.target.value === 'off' ? 0 : 100)
            }
          >
            <option value="inherit">Use global setting · {global || 'Off'}</option>
            <option value="off">Off</option>
            <option value="custom">Custom limit</option>
          </select>
        </label>
        {mode === 'custom' && (
          <label>
            Comments per video
            <input
              type="number"
              min="1"
              max="100000"
              step="1"
              value={Number.isNaN(value) ? '' : (value ?? '')}
              onChange={e =>
                change(e.target.valueAsNumber === 0 ? Number.NaN : e.target.valueAsNumber)
              }
            />
          </label>
        )}
      </div>
      <p>
        Applies to future downloads and reindexing. The global sort order still applies. Saving
        leaves existing comments in place.
      </p>
      <hr />
      {value !== saved ? (
        <p>Save or cancel your indexing change before reviewing existing comments.</p>
      ) : (
        <Purge
          key={id}
          id={id}
          disabled={saved === 0 || (saved === null && !global)}
          busy={busy}
          setBusy={setBusy}
        />
      )}
    </>
  );
}
