import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { PlaylistEntryType, PlaylistType } from '../api/loader/loadPlaylistById';
import APIClient from '../functions/APIClient';
import Routes from '../configuration/routes/RouteList';
import useBatch from './useBatch';
import { Eye } from './WatchedCheckBox';

type Props = { playlist: PlaylistType; admin: boolean };
export default function MissingVideos({ playlist, admin }: Props) {
  const missing = playlist.playlist_entries.filter(entry => entry.availability !== 'saved');
  const preference = localStorage.getItem('channelvault.missing');
  const navigate = useNavigate();
  const [waiting, setWaiting] = useState<PlaylistEntryType>();
  const base = '/api/playlist/' + encodeURIComponent(playlist.playlist_id) + '/missing/';
  const { playlist_id, playlist_name } = playlist;
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, select] = useState<PlaylistEntryType>();
  const [busy, setBusy] = useState(false);
  const [jobs, setJobs] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  useEffect(() => {
    if (!waiting) return;
    const id = waiting.youtube_id;
    let active = true;
    let timer: number;
    const until = Date.now() + 30 * 60 * 1000;
    async function check() {
      if (!active) return;
      if (Date.now() >= until) {
        setWaiting(undefined);
        setError('Stopped waiting after 30 minutes. Check Jobs for download progress.');
        return;
      }
      if (!document.hidden) {
        try {
          const result = await APIClient<Pick<PlaylistEntryType, 'availability'>>(
            base + encodeURIComponent(id) + '/',
          );
          if (!active) return;
          const state = result.data?.availability;
          if (state === 'saved' && !document.hidden) {
            const playback = {
              id: playlist_id,
              name: playlist_name,
              ids: [id],
              position: 0,
              shuffled: false,
            };
            navigate(Routes.Video(id), { state: { playback } });
            return;
          }
          if (result.status !== 200 || !state || !['missing', 'queued', 'saved'].includes(state)) {
            setWaiting(undefined);
            setError('Could not confirm playback is available. Check Jobs for details.');
            return;
          }
        } catch {
          if (!active) return;
          setWaiting(undefined);
          setError('Could not check download progress. Check Jobs for details.');
          return;
        }
      }
      timer = window.setTimeout(check, 5000);
    }
    timer = window.setTimeout(check, 5000);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [base, navigate, playlist_id, playlist_name, waiting]);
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
  if (!missing.length && !waiting && !error) return null;
  async function request(mode: 'now' | 'queue', entry = selected, play = false) {
    if (!entry || busy || !admin) return;
    const id = entry.youtube_id;
    setBusy(true);
    setError('');
    try {
      const response = await APIClient<{ task_id: string }>(
        base + encodeURIComponent(id) + '/?mode=' + mode,
        { method: 'POST' },
      );
      if (response.status !== 202 || !response.data?.task_id) {
        setError(response.error?.error || 'Check Jobs before retrying.');
        return;
      }
      const job = response.data.task_id;
      setJobs(prev => ({ ...prev, [id]: job }));
      if (play) setWaiting(entry);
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
      {waiting && (
        <div role="status">
          Waiting for {waiting.title} to finish downloading. Keep this page open.{' '}
          <button onClick={() => setWaiting(undefined)}>Stop waiting</button>
        </div>
      )}
      {error && !selected && <p role="alert">{error}</p>}
      {batch.bar}
      <ol>
        {missing.map((entry, index) => {
          const { youtube_id: id, title, availability: status } = entry;
          const job = jobs[id];
          const canRequest = admin && !job && (status === 'missing' || status === 'queued');
          const label = entry.idx + 1 + '. ' + title;
          const direct =
            canRequest &&
            (preference === 'now' || (preference === 'queue' && status === 'missing'));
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
                {preference === 'youtube' && /^[A-Za-z0-9_-]{11}$/.test(id) ? (
                  <a
                    href={'https://www.youtube.com/watch?v=' + id}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {label} ↗
                  </a>
                ) : direct ? (
                  <button
                    type="button"
                    className="cv-missing-action"
                    disabled={busy || (!!waiting && preference === 'now')}
                    onClick={() => request(preference, entry, preference === 'now')}
                  >
                    {label} ·{' '}
                    {preference === 'now' ? 'Download and play' : 'Add to scheduled queue'}
                  </button>
                ) : (
                  <span className="cv-missing-title" title="Not available for local playback">
                    {label}
                  </span>
                )}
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
        onClose={() => {
          select(undefined);
          setError('');
        }}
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
