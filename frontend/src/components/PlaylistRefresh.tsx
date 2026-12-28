import { useContext, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import type { PlaylistType } from '../api/loader/loadPlaylistById';
import queueReindex from '../api/actions/queueReindex';
import Routes from '../configuration/routes/RouteList';
import { ActivityContext } from './activityContext';

export default function PlaylistRefresh({ playlist }: { playlist: PlaylistType }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [job, setJob] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const { refresh } = useContext(ActivityContext);
  const ids = [
    ...new Set(playlist.playlist_entries.filter(e => e.downloaded).map(e => e.youtube_id)),
  ];
  const custom = playlist.playlist_type === 'custom';
  async function start(mode: 'full' | 'list' | 'videos') {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      const result =
        mode === 'videos'
          ? await queueReindex(ids, 'video')
          : await queueReindex([playlist.playlist_id], 'playlist', mode === 'full');
      if (!result.data?.task_id) throw Error();
      setJob(result.data.task_id);
      ref.current?.close();
      refresh();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" onClick={() => ref.current?.showModal()}>
        Reindex
      </button>
      {job && <Link to={Routes.Jobs + '?job=' + job}>View job</Link>}
      <dialog className="cv-confirm" ref={ref} aria-label="Reindex playlist">
        <h2>Reindex {playlist.playlist_name}</h2>
        <p>Refresh metadata without downloading media.</p>
        <div className="cv-pl-actions">
          {!custom && (
            <button disabled={busy} onClick={() => start('full')}>
              Full refresh
            </button>
          )}
          {!custom && (
            <button disabled={busy} onClick={() => start('list')}>
              Playlist only
            </button>
          )}
          <button disabled={busy || !ids.length} onClick={() => start('videos')}>
            Saved videos only ({ids.length})
          </button>
          <button disabled={busy} onClick={() => ref.current?.close()}>
            Cancel
          </button>
        </div>
        {error && <p role="alert">Couldn’t confirm the request. Check Jobs before retrying.</p>}
      </dialog>
    </>
  );
}
