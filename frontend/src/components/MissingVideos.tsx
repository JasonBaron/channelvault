import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import type { PlaylistEntryType, PlaylistType } from '../api/loader/loadPlaylistById';
import APIClient from '../functions/APIClient';
import Routes from '../configuration/routes/RouteList';
import useBatch from './useBatch';
import { Eye } from './WatchedCheckBox';

type Props = { playlist: PlaylistType; admin: boolean };
export default function MissingVideos({ playlist, admin }: Props) {
  const missing = playlist.playlist_entries.filter(entry => !entry.downloaded);
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, select] = useState<PlaylistEntryType>();
  const [busy, setBusy] = useState(false);
  const [jobs, setJobs] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const eligible = missing
    .filter(e => admin && !jobs[e.youtube_id] && e.availability === 'missing')
    .map(e => ({ id: e.youtube_id, title: e.title }));
  const batch = useBatch(
    'missing videos',
    eligible,
    [
      {
        name: 'Add to queue',
        run: async ids => {
          const result = await APIClient<{ task_id: string }>(
            '/api/playlist/' + playlist.playlist_id + '/missing/?mode=selected',
            { method: 'POST', body: { ids } },
          );
          const job = result.data?.task_id;
          if (result.status !== 202 || !job) throw Error();
          setJobs(prev => ({ ...prev, ...Object.fromEntries(ids.map(id => [id, job])) }));
          return result;
        },
      },
    ],
    () => {},
    true,
  );
  if (!missing.length) return null;
  async function request(mode: 'now' | 'queue') {
    if (!selected || busy) return;
    const id = selected.youtube_id;
    setBusy(true);
    setError('');
    try {
      const response = await APIClient<{ task_id: string }>(
        '/api/playlist/' +
          encodeURIComponent(playlist.playlist_id) +
          '/missing/' +
          encodeURIComponent(id) +
          '/?mode=' +
          mode,
        { method: 'POST' },
      );
      if (response.status !== 202 || !response.data?.task_id) {
        setError(response.error?.error || 'Check Jobs before retrying.');
        return;
      }
      const job = response.data.task_id;
      setJobs(prev => ({ ...prev, [id]: job }));
      dialog.current?.close();
    } catch {
      setError('Couldn’t confirm this request. Check Jobs before retrying.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="cv-missing">
      <summary>Missing videos · {missing.length}</summary>
      {batch.bar}
      <ol>
        {missing.map((entry, index) => {
          const { youtube_id: id, title, availability: status } = entry;
          const job = jobs[id];
          const canRequest = admin && !job && (status === 'missing' || status === 'queued');
          function open() {
            select(entry);
            setError('');
            dialog.current?.showModal();
          }
          return (
            <li key={index}>
              {batch.pick(id)}
              {canRequest && (
                <button
                  type="button"
                  className="cv-eye"
                  title="Download options"
                  aria-label={'Download options · ' + title}
                  onClick={open}
                >
                  <Eye watched={false} />
                </button>
              )}
              <span>
                {entry.idx + 1}. {title}
              </span>
              {job ? (
                <Link to={Routes.Jobs + '?job=' + job}>Requested · View job</Link>
              ) : canRequest ? (
                <button type="button" onClick={open}>
                  {status === 'queued' ? 'Queued · Download now' : 'Download options'}
                </button>
              ) : (
                <span>{status || 'Status unavailable'}</span>
              )}
            </li>
          );
        })}
      </ol>
      <dialog
        ref={dialog}
        aria-labelledby="missing-title"
        onCancel={e => {
          if (busy) e.preventDefault();
        }}
      >
        <h3 id="missing-title">{selected?.title}</h3>
        <p>
          {selected?.availability === 'queued'
            ? 'Already in the regular queue.'
            : 'This video isn’t saved.'}{' '}
          Download now runs outside the schedule and waits for any active download.
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="button-box">
          <button disabled={busy} onClick={() => request('now')}>
            Download now
          </button>
          {selected?.availability !== 'queued' && (
            <button disabled={busy} onClick={() => request('queue')}>
              Add to queue
            </button>
          )}
          <button disabled={busy} onClick={() => dialog.current?.close()}>
            Cancel
          </button>
        </div>
      </dialog>
    </details>
  );
}
