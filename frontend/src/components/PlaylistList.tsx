import useBatch from './useBatch';
import useIsAdmin from '../functions/useIsAdmin';
import APIClient from '../functions/APIClient';
import { PlaylistActions, type HiddenRule } from './PlaylistManagement';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import updatePlaylistSubscription from '../api/actions/updatePlaylistSubscription';
import PlaylistDates from './PlaylistDates';
import Button from './Button';
import PlaylistThumbnail from './PlaylistThumbnail';
import LoadingIndicator from './LoadingIndicator';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { PlaylistType } from '../api/loader/loadPlaylistById';

type PlaylistListProps = {
  playlistList: PlaylistType[] | undefined;
  rules?: HiddenRule[];
  setRefresh: (status: boolean) => void;
};

const PlaylistList = ({ playlistList, setRefresh, rules }: PlaylistListProps) => {
  const { userConfig } = useUserConfigStore();
  const viewStyle = userConfig.view_style_playlist;

  const admin = useIsAdmin();
  const rows = (playlistList ?? [])
    .filter(p => rules && p.playlist_type === 'regular')
    .map(p => ({ id: p.playlist_id, title: p.playlist_name }));
  const visibility = (id: string, hide: boolean) =>
    APIClient('/api/playlist/visibility/', {
      method: 'POST',
      body: { kind: 'playlist', target: id, playlist: hide ? id : undefined, hide },
    });
  const batch = useBatch(
    'playlists',
    rows,
    [
      { name: 'Hide', each: id => visibility(id, true) },
      { name: 'Restore visibility', each: id => visibility(id, false) },
      ...(admin
        ? [
            {
              name: 'Download missing',
              each: (id: string) =>
                APIClient('/api/playlist/' + id + '/missing/', { method: 'POST' }),
            },
            {
              name: 'Delete playlists',
              warning:
                'Remove these imports and their subscriptions for everyone. Saved videos and queued downloads stay. A channel scan can import the playlists again.',
              preview: async (id: string) => {
                const result = await APIClient<{
                  name: string;
                  token: string;
                  saved: number;
                  entries: number;
                  subscribed: boolean;
                }>('/api/playlist/' + id + '/remove/', {
                  method: 'POST',
                  body: { action: 'preview' },
                });
                const p = result.data;
                if (result.status !== 200 || !p?.token) throw Error();
                return {
                  token: p.token,
                  title:
                    p.name +
                    ' · ' +
                    p.saved +
                    '/' +
                    p.entries +
                    ' saved' +
                    (p.subscribed ? ' · subscribed' : ''),
                };
              },
              each: (id: string, token?: string) =>
                APIClient('/api/playlist/' + id + '/remove/', {
                  method: 'POST',
                  body: { action: 'remove', token },
                }),
            },
          ]
        : []),
    ],
    () => setRefresh(true),
  );
  if (!playlistList) {
    return <LoadingIndicator />;
  }
  if (playlistList.length === 0) {
    return <h2>No playlists found...</h2>;
  }

  return (
    <>
      {batch.bar}
      {playlistList.map((playlist: PlaylistType) => {
        const counts = playlist.playlist_counts;
        return (
          <div
            key={playlist.playlist_id}
            className={`playlist-item cv-pick-container ${viewStyle}`}
          >
            {batch.pick(playlist.playlist_id)}
            <div className="playlist-thumbnail">
              <PlaylistThumbnail
                playlistId={playlist.playlist_id}
                playlistThumbnail={playlist.playlist_thumbnail}
              />
            </div>
            <div className={`playlist-desc ${viewStyle}`}>
              <Link className="cv-playlist-open" to={Routes.Playlist(playlist.playlist_id)}>
                {playlist.playlist_type !== 'custom' && <h3>{playlist.playlist_channel}</h3>}
                <h2>{playlist.playlist_name}</h2>
              </Link>
              {counts ? (
                <p>
                  <strong>
                    {counts.downloaded}/{counts.total} downloaded
                  </strong>{' '}
                  · {counts.watched} watched · {counts.unwatched} unwatched
                </p>
              ) : (
                rules && <p>Download counts unavailable</p>
              )}
              <PlaylistDates playlist={playlist} />

              {playlist.playlist_type != 'custom' && (
                <>
                  {playlist.playlist_subscribed && (
                    <Button
                      label="Unsubscribe"
                      className="unsubscribe"
                      type="button"
                      title={`Unsubscribe from ${playlist.playlist_name}`}
                      onClick={async () => {
                        await updatePlaylistSubscription(playlist.playlist_id, false);
                        setRefresh(true);
                      }}
                    />
                  )}

                  {!playlist.playlist_subscribed && (
                    <Button
                      label="Subscribe"
                      type="button"
                      title={`Subscribe to ${playlist.playlist_name}`}
                      onClick={async () => {
                        await updatePlaylistSubscription(playlist.playlist_id, true);
                        setRefresh(true);
                      }}
                    />
                  )}
                  {rules && (
                    <PlaylistActions
                      item={playlist}
                      rules={rules}
                      refresh={() => setRefresh(true)}
                    />
                  )}
                </>
              )}
            </div>
          </div>
        );
      })}
    </>
  );
};

export default PlaylistList;
