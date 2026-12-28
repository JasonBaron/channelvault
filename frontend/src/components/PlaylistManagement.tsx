import { useState } from 'react';
import type { PlaylistType } from '../api/loader/loadPlaylistById';
import APIClient from '../functions/APIClient';
import useIsAdmin from '../functions/useIsAdmin';
import './PlaylistFilters.css';

export type HiddenRule = { kind: 'playlist' | 'channel'; target: string; label: string };
type Preview = { token: string; name: string; subscribed: boolean; entries: number; saved: number };

export function VisibilityButton({
  kind,
  target,
  playlist,
  refresh,
  children,
}: {
  kind: HiddenRule['kind'];
  target: string;
  playlist?: string;
  refresh: () => void;
  children: React.ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function change() {
    setBusy(true);
    setFailed(false);
    try {
      const res = await APIClient('/api/playlist/visibility/', {
        method: 'POST',
        body: { kind, target, playlist, hide: !!playlist },
      });
      if (res.status !== 204) throw Error();
      refresh();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button type="button" disabled={busy} onClick={change}>
        {children}
      </button>
      {failed && <span role="alert">Could not change visibility. Refresh and retry.</span>}
    </>
  );
}

export function HiddenPlaylists({
  rules,
  show,
  toggle,
  refresh,
}: {
  rules?: HiddenRule[];
  show: boolean;
  toggle: () => void;
  refresh: () => void;
}) {
  return (
    <>
      <button type="button" className="cv-hidden-toggle" aria-expanded={show} onClick={toggle}>
        {show ? 'Hide again' : 'Show hidden'}
        {rules?.length ? ' (' + rules.length + ')' : ''}
      </button>
      {show && (
        <div className="cv-hidden-rules">
          <strong>Hidden for your account</strong>
          <p>
            The list includes hidden playlists matching your filters. Restore a rule below to show
            those playlists by default.
          </p>
          {!rules?.length && <p>No hidden playlists or channels.</p>}
          {rules?.map(r => (
            <div key={r.kind + r.target}>
              <span title={r.target}>
                {r.kind === 'channel' ? 'All playlists from ' : 'Playlist · '}
                {r.label}
              </span>
              <VisibilityButton kind={r.kind} target={r.target} refresh={refresh}>
                Restore
              </VisibilityButton>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export function RemoveImport({ id, removed }: { id: string; removed: () => void }) {
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run(token?: string) {
    setBusy(true);
    setError('');
    setPreview(undefined);
    try {
      const res = await APIClient<Preview>('/api/playlist/' + id + '/remove/', {
        method: 'POST',
        body: token ? { action: 'remove', token } : { action: 'preview' },
      });
      if (token && res.status === 204) removed();
      else if (!token && res.status === 200 && res.data?.token) setPreview(res.data);
      else setError(res.error?.error || 'Playlist unavailable. Refresh and retry.');
    } catch {
      setError('Could not verify the playlist. Refresh and retry.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {!preview && (
        <button type="button" className="danger-button" disabled={busy} onClick={() => run()}>
          {busy ? 'Checking…' : 'Delete playlist'}
        </button>
      )}
      {preview && (
        <div className="cv-delete-import" role="group" aria-label="Confirm playlist deletion">
          <strong>Delete {preview.name} from ChannelVault for everyone?</strong>
          <p>
            {preview.entries} entries · {preview.saved} marked saved.{' '}
            {preview.subscribed && 'This ends the playlist subscription. '}
            Saved videos, queued downloads, other playlists and YouTube stay unchanged. A future
            channel scan can import this playlist again.
          </p>
          <button type="button" onClick={() => setPreview(undefined)}>
            Cancel
          </button>
          <button type="button" className="danger-button" onClick={() => run(preview.token)}>
            Delete playlist only
          </button>
        </div>
      )}
      {error && <span role="alert">{error}</span>}
    </>
  );
}

export function PlaylistActions({
  item,
  rules,
  refresh,
}: {
  item: PlaylistType;
  rules: HiddenRule[];
  refresh: () => void;
}) {
  const admin = useIsAdmin();
  const id = item.playlist_id;
  const cid = item.playlist_channel_id;
  const hidden = rules.some(r => r.kind === 'playlist' && r.target === id);
  const ownerHidden = rules.some(r => r.kind === 'channel' && r.target === cid);
  return (
    <details className="cv-playlist-actions">
      <summary>{hidden || ownerHidden ? 'Hidden · Manage' : 'Manage'}</summary>
      <p>Hiding only changes what you see in Playlists. Subscriptions and downloads continue.</p>
      <VisibilityButton
        kind="playlist"
        target={id}
        playlist={hidden ? undefined : id}
        refresh={refresh}
      >
        {hidden ? 'Restore playlist' : 'Hide playlist'}
      </VisibilityButton>
      {cid && (
        <VisibilityButton
          kind="channel"
          target={cid}
          playlist={ownerHidden ? undefined : id}
          refresh={refresh}
        >
          {ownerHidden ? 'Restore channel' : 'Hide all playlists from ' + item.playlist_channel}
        </VisibilityButton>
      )}
      {admin && <RemoveImport id={id} removed={refresh} />}
    </details>
  );
}
