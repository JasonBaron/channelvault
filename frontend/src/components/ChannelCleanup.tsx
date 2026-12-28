import { useState } from 'react';
import APIClient from '../functions/APIClient';
import humanFileSize from '../functions/humanFileSize';

type FileRow = {
  id: string;
  title: string;
  bytes: number;
  downloaded: number;
  watched: boolean;
  type: string;
  tracks: 'video' | 'audio' | 'unknown';
};
type Preview = { rows: FileRow[]; token: string; limit: number };
const labels = { videos: 'Videos', shorts: 'Shorts', streams: 'Replays' };
function total(rows: FileRow[]) {
  return humanFileSize(rows.reduce((sum, row) => sum + row.bytes, 0));
}

export default function ChannelCleanup({ id, archived }: { id: string; archived: boolean }) {
  const [types, setTypes] = useState<string[]>([]);
  const [tracks, setTracks] = useState('all');
  const [days, setDays] = useState(30);
  const [keep, setKeep] = useState(0);
  const [watched, setWatched] = useState(true);
  const [preview, setPreview] = useState<Preview>();
  const [ids, setIds] = useState<string[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const selected = preview?.rows.filter(row => ids.includes(row.id)) || [];
  const valid =
    types.length > 0 && [days, keep].every(n => Number.isInteger(n) && n >= 0 && n <= 100000);
  function reset() {
    setIds([]);
    setConfirm(false);
    setPreview(undefined);
    setNotice('');
    setError('');
  }
  async function run(remove: boolean) {
    if (busy || !valid || (remove && (!preview || !confirm || !selected.length))) return;
    setBusy(true);
    setError('');
    const url = '/api/channel/' + id + '/cleanup/';
    try {
      if (remove) {
        const response = await APIClient<{ deleted: string[] }>(url, {
          method: 'POST',
          body: { action: 'delete', ids, token: preview?.token },
        });
        reset();
        if (response.status !== 200 || response.data?.deleted.length !== ids.length)
          throw Error(response.error?.error || 'Check the library before retrying.');
        setNotice(
          'Deleted ' +
            ids.length +
            ' and excluded them from future downloads. Reload to refresh channel totals.',
        );
      } else {
        reset();
        const response = await APIClient<Preview>(url, {
          method: 'POST',
          body: { action: 'preview', types, tracks, days, keep, watched_only: watched },
        });
        if (response.status !== 200 || !response.data?.token)
          throw Error(response.error?.error || 'Couldn’t preview files.');
        setPreview(response.data);
      }
    } catch (e) {
      reset();
      setError((e as { message?: string })?.message || 'Check the library and preview again.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="cvp-cleanup">
      <summary>Clean up saved media</summary>
      {archived ? (
        <p>Archive protection is on. Cleanup is disabled.</p>
      ) : (
        <>
          <p>
            Choose whole files to delete from this channel, including any audio. This is a one-time
            action. It does not convert files or change download rules.
          </p>
          <fieldset disabled={busy || confirm} onChange={reset}>
            <div className="cvp-types">
              {Object.entries(labels).map(([type, label]) => (
                <label className="cvp-check" key={type}>
                  <input
                    type="checkbox"
                    checked={types.includes(type)}
                    onChange={e =>
                      setTypes(e.target.checked ? [...types, type] : types.filter(t => t !== type))
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
            <div className="cvp-row">
              <label>
                Saved format
                <select value={tracks} onChange={e => setTracks(e.target.value)}>
                  <option value="all">All formats</option>
                  <option value="video">Contains video</option>
                  <option value="audio">Audio only</option>
                </select>
              </label>
              <label>
                Minimum days since download
                <input
                  type="number"
                  min="0"
                  max="100000"
                  value={Number.isNaN(days) ? '' : days}
                  onChange={e => setDays(e.target.valueAsNumber)}
                />
              </label>
              <label>
                Keep newest across selected types
                <input
                  type="number"
                  min="0"
                  max="100000"
                  value={Number.isNaN(keep) ? '' : keep}
                  onChange={e => setKeep(e.target.valueAsNumber)}
                />
              </label>
            </div>
            <label className="cvp-check">
              <input
                type="checkbox"
                checked={watched}
                onChange={e => setWatched(e.target.checked)}
              />
              Watched only
            </label>
            <button type="button" disabled={!valid} onClick={() => run(false)}>
              Preview cleanup
            </button>
          </fieldset>
          {busy && <p role="status">{confirm ? 'Deleting selected files…' : 'Checking files…'}</p>}
          {error && <p role="alert">{error}</p>}
          {notice && (
            <p role="status">
              {notice}{' '}
              <button type="button" onClick={() => window.location.reload()}>
                Reload
              </button>
            </p>
          )}
          {preview && (
            <>
              <p>
                {preview.rows.length} eligible · {total(preview.rows)} estimated on disk. Skips
                protected, in-progress, linked and missing files. Select up to {preview.limit}{' '}
                within five minutes.
              </p>
              <div className="cvp-choices">
                {(confirm ? selected : preview.rows).map(row => (
                  <label key={row.id} className="cvp-check">
                    <input
                      type="checkbox"
                      disabled={
                        confirm || busy || (!ids.includes(row.id) && ids.length >= preview.limit)
                      }
                      checked={ids.includes(row.id)}
                      onChange={e =>
                        setIds(e.target.checked ? [...ids, row.id] : ids.filter(v => v !== row.id))
                      }
                    />
                    <span>
                      {row.title} · {row.type} ·{' '}
                      {row.tracks === 'audio'
                        ? 'Audio only'
                        : row.tracks === 'video'
                          ? 'Contains video'
                          : 'Unknown format'}{' '}
                      · {new Date(row.downloaded * 1000).toLocaleDateString()} ·{' '}
                      {row.watched ? 'Watched' : 'Unwatched'} · {humanFileSize(row.bytes)}
                    </span>
                  </label>
                ))}
              </div>
              <p role="status">
                {selected.length} selected · Estimated space recovered {total(selected)}
              </p>
              {confirm && (
                <p role="alert">
                  Permanently delete the selected files, their library records, subtitles and
                  indexed comments? They will be excluded from future downloads.
                </p>
              )}
              <div className="cvp-actions">
                {confirm ? (
                  <button
                    type="button"
                    className="cvp-purge"
                    disabled={busy}
                    onClick={() => run(true)}
                  >
                    Permanently delete {ids.length}
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={!ids.length || busy}
                    onClick={() => setConfirm(true)}
                  >
                    Review deletion
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => (confirm ? setConfirm(false) : reset())}
                >
                  Cancel
                </button>
              </div>
            </>
          )}
        </>
      )}
    </details>
  );
}
