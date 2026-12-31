import { loadFailed } from '../stores/RequestNotice';
import { Fragment, useEffect, useState } from 'react';
import { Link, useNavigate, useOutletContext, useParams, useSearchParams } from 'react-router-dom';
import loadPlaylistById, { PlaylistResponseType } from '../api/loader/loadPlaylistById';
import { OutletContextType } from './Base';
import { VideoType } from './Home';
import Filterbar from '../components/Filterbar';
import loadChannelById, { ChannelResponseType } from '../api/loader/loadChannelById';
import VideoList from '../components/VideoList';
import Pagination, { PaginationType } from '../components/Pagination';
import ChannelOverview from '../components/ChannelOverview';
import Linkify from '../components/Linkify';
import {
  ViewStyleNames,
  ViewStyleNamesType,
  ViewStylesEnum,
} from '../configuration/constants/ViewStyle';
import updatePlaylistSubscription from '../api/actions/updatePlaylistSubscription';
import MissingVideos from '../components/MissingVideos';
import PlaylistRefresh from '../components/PlaylistRefresh';
import './Playlist.css';
import { VisibilityButton, RemoveImport } from '../components/PlaylistManagement';
import deletePlaylist from '../api/actions/deletePlaylist';
import Routes from '../configuration/routes/RouteList';
import PlaylistDates from '../components/PlaylistDates';
import updateWatchedState from '../api/actions/updateWatchedState';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import { PlaybackRequest } from '../components/PlaybackHost';
import formatTime from '../functions/formatTime';
import { resumePlayback, type Playback, startPlayback } from '../functions/playlistPlayback';
import Button from '../components/Button';
import loadVideoListByFilter, {
  VideoTypes,
  WatchTypes,
  WatchTypesEnum,
} from '../api/loader/loadVideoListByPage';
import useIsAdmin from '../functions/useIsAdmin';
import { useUserConfigStore } from '../stores/UserConfigStore';
import APIClient, { ApiResponseType } from '../functions/APIClient';
import NotFound from './NotFound';
import updatePlaylistSortOrder from '../api/actions/updatePlaylistSortOrder';
import { useFilterBarTempConf } from '../stores/FilterbarTempConf';
import { HideWatchedType, HideWatchedName } from '../configuration/constants/HideWatched';

export type VideoResponseType = {
  data?: VideoType[];
  paginate?: PaginationType;
};

function DownloadMissing({ id, count }: { id: string; count: number }) {
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState('');
  const [notice, setNotice] = useState('');
  async function queueMissing() {
    if (busy || job) return;
    setBusy(true);
    setNotice('');
    try {
      const result = await APIClient<{ task_id: string; count: number }>(
        '/api/playlist/' + encodeURIComponent(id) + '/missing/',
        { method: 'POST' },
      );
      if (result.status === 204) {
        setNotice('No missing videos to queue in the indexed playlist.');
      } else if (result.status === 202 && result.data?.task_id) {
        setJob(result.data.task_id);
        setNotice(
          'Checking ' +
            result.data.count +
            (result.data.count === 1 ? ' missing video.' : ' missing videos.'),
        );
      } else {
        setNotice(result.error?.error || 'Couldn’t check this playlist. Try again.');
      }
    } catch {
      setNotice('Couldn’t confirm the request. Check Jobs before retrying.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Button type="button" disabled={busy || !!job || !count} onClick={queueMissing}>
        {busy ? 'Checking…' : 'Download missing (' + count + ')'}
      </Button>
      {notice && (
        <span role="status">
          {notice} {job && <Link to={Routes.Jobs + '?job=' + job}>View job</Link>}
        </span>
      )}
    </>
  );
}

const Playlist = () => {
  const { playlistId } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const videoId = searchParams.get('videoId');

  const { userConfig } = useUserConfigStore();
  const { filterHeight } = useFilterBarTempConf();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;
  const isAdmin = useIsAdmin();

  const [notice, setNotice] = useState('');
  const [pending, setPending] = useState(false);
  const [refresh, setRevision] = useState(0);
  function setRefresh(requested: boolean) {
    if (requested) setRevision(value => value + 1);
  }
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);

  const [playlistResponse, setPlaylistResponse] = useState<ApiResponseType<PlaylistResponseType>>();
  const [channelResponse, setChannelResponse] = useState<ApiResponseType<ChannelResponseType>>();
  const [videoResponse, setVideoResponse] = useState<ApiResponseType<VideoResponseType>>();

  const { data: playlistResponseData, error: playlistResponseError } = playlistResponse ?? {};
  const { data: channelResponseData } = channelResponse ?? {};
  const { data: videoResponseData } = videoResponse ?? {};

  const playlist = playlistResponseData;
  const channel = channelResponseData;

  const pagination = videoResponseData?.paginate;

  const playlistEntries = playlistResponseData?.playlist_entries;

  const videoInPlaylistCount = Number(playlistEntries?.length);

  const viewStyle = userConfig.view_style_home; // its a list of videos, so view_style_home
  const gridItems = userConfig.grid_items;
  const isGridView = viewStyle === ViewStylesEnum.Grid;
  const gridView = isGridView ? `boxed-${gridItems}` : '';
  const gridViewGrid = isGridView ? `grid-${gridItems}` : '';

  useEffect(() => {
    let active = true;
    (async () => {
      const playlist = await loadPlaylistById(playlistId, true);
      const video = await loadVideoListByFilter({
        playlist: playlistId,
        page: currentPage,
        watch:
          userConfig.hide_watched_playlist === null
            ? null
            : ((userConfig.hide_watched_playlist
                ? WatchTypesEnum.Watched
                : WatchTypesEnum.Unwatched) as WatchTypes),
        type: userConfig.vid_type_filter as VideoTypes,
        height: filterHeight,
      });

      if (!active) return;
      setPlaylistResponse(playlist);
      setVideoResponse(video);

      const { data: playlistResponseData } = playlist ?? {};

      const isCustomPlaylist = playlistResponseData?.playlist_type === 'custom';
      if (!isCustomPlaylist) {
        const channel = await loadChannelById(playlistResponseData?.playlist_channel_id || '');
        if (!active) return;
        setChannelResponse(channel);
      }
    })().catch(loadFailed);
    return () => {
      active = false;
    };
  }, [
    playlistId,
    userConfig.hide_watched_playlist,
    userConfig.vid_type_filter,
    filterHeight,
    refresh,
    currentPage,
    videoId,
  ]);

  const errorMessage = playlistResponseError?.error;

  if (errorMessage) {
    return <NotFound failType="playlist" />;
  }

  if (!playlist || !playlistId || playlist.playlist_id !== playlistId) return [];

  const isCustomPlaylist = playlist.playlist_type === 'custom';
  const playback = startPlayback(playlist, false);
  const resume = resumePlayback(playback, playlist.resume);
  const playable = new Set(playback.ids);
  const saved = playlist.playlist_entries.filter(e => playable.has(e.youtube_id));
  const videoArchivedCount = saved.length;
  const watchedCount = saved.filter(e => e.watched).length;
  const videos = videoResponseData?.data?.filter(video => playable.has(video.youtube_id));
  const allWatched = saved.every(e => e.watched);
  const verified = playlist.playlist_entries.every(e => e.availability);
  const missingCount = playlist.playlist_entries.filter(e => e.availability === 'missing').length;
  async function change(run: () => Promise<{ status: number }>) {
    setPending(true);
    setNotice('');
    try {
      const result = await run();
      if (result.status !== 200) throw Error();
      setRefresh(true);
    } catch {
      setNotice('Could not verify the change. Refresh and check the playlist.');
    } finally {
      setPending(false);
    }
  }
  function openQueue(queue: Playback) {
    const id = queue.ids[queue.position];
    if (id) navigate(Routes.Video(id), { state: { playback: queue } });
  }
  function play(shuffled: boolean, ids?: string[]) {
    if (!playlist || playlist.playlist_id !== playlistId) return;
    openQueue({ ...startPlayback(playlist, shuffled, ids), offset: 0 });
  }

  // Reset controls on playlist navigation. Siblings must not share the playlist ID as a key.
  return (
    <Fragment key={playlistId}>
      <title>{`ChannelVault | Playlist: ${playlist.playlist_name}`}</title>
      <ScrollToTopOnNavigate />
      <div className="boxed-content">
        <section className="cv-pl-head">
          <div className="cv-pl-top">
            <span>Playlist</span>
            <h1>{playlist.playlist_name}</h1>
            {verified && (
              <>
                <strong>
                  {videoArchivedCount}/{videoInPlaylistCount} saved
                </strong>
                <span>
                  {watchedCount} watched · {videoArchivedCount - watchedCount} unwatched
                </span>
              </>
            )}
            {!isCustomPlaylist && (
              <Link to={Routes.Channel(playlist.playlist_channel_id)}>
                {playlist.playlist_channel}
              </Link>
            )}
            {!isCustomPlaylist &&
              (playlist.playlist_active ? (
                <a
                  href={'https://www.youtube.com/playlist?list=' + playlistId}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  YouTube ↗
                </a>
              ) : (
                <span>YouTube inactive</span>
              ))}
          </div>

          <div className="cv-pl-actions" role="group" aria-label="Playlist actions">
            {resume && (
              <button
                title={saved.find(row => row.youtube_id === resume.ids[resume.position])?.title}
                onClick={() => openQueue(resume)}
              >
                Resume{resume.audio ? ' audio' : ''} · {resume.position + 1} of {resume.ids.length}{' '}
                · {formatTime(resume.offset ?? 0)}
              </button>
            )}
            <Button
              label="Play all"
              title="Play all saved entries across pages"
              disabled={!videoArchivedCount}
              onClick={() => play(false)}
            />
            {isAdmin && (
              <Button
                label="Listen all"
                title="Play saved entries in audio only, in playlist order"
                disabled={!videoArchivedCount}
                onClick={() => openQueue({ ...playback, offset: 0, audio: true })}
              />
            )}
            <Button label="Shuffle" disabled={videoArchivedCount < 2} onClick={() => play(true)} />
            {isAdmin && !isCustomPlaylist && (
              <button
                disabled={pending}
                aria-pressed={playlist.playlist_sort_order === 'bottom'}
                onClick={() =>
                  change(() =>
                    updatePlaylistSortOrder(
                      playlistId,
                      playlist.playlist_sort_order === 'bottom' ? 'top' : 'bottom',
                    ),
                  )
                }
              >
                {playlist.playlist_sort_order === 'bottom' ? 'Original order' : 'Reverse order'}
              </button>
            )}
            {isAdmin && !!saved.length && (
              <button
                disabled={!verified || pending}
                onClick={() =>
                  change(() => updateWatchedState({ id: playlistId, is_watched: !allWatched }))
                }
              >
                {allWatched ? 'Mark as unwatched' : 'Mark as watched'}
              </button>
            )}
            {isAdmin && <PlaylistRefresh playlist={playlist} />}
            {isAdmin && !isCustomPlaylist && (
              <button
                disabled={pending}
                onClick={() =>
                  change(() =>
                    updatePlaylistSubscription(playlistId, !playlist.playlist_subscribed),
                  )
                }
              >
                {playlist.playlist_subscribed ? 'Unsubscribe' : 'Subscribe'}
              </button>
            )}
            {isAdmin && !isCustomPlaylist && missingCount > 0 && (
              <DownloadMissing id={playlistId} count={missingCount} />
            )}
            <div className="cv-pl-end">
              {!isCustomPlaylist && (
                <VisibilityButton
                  kind="playlist"
                  playlist={playlistId}
                  target={playlistId}
                  refresh={() => navigate(Routes.Playlists)}
                >
                  Hide playlist
                </VisibilityButton>
              )}
              {isAdmin && !isCustomPlaylist && (
                <RemoveImport id={playlistId} removed={() => navigate(Routes.Playlists)} />
              )}
              {isAdmin && isCustomPlaylist && !showDeleteConfirm && (
                <Button
                  label="Delete playlist"
                  className="danger-button"
                  id="delete-item"
                  onClick={() => setShowDeleteConfirm(!showDeleteConfirm)}
                />
              )}

              {isAdmin && isCustomPlaylist && showDeleteConfirm && (
                <div className="delete-confirm">
                  <span>
                    Delete {playlist.playlist_name}? Delete all also excludes deleted videos from
                    future downloads.
                  </span>

                  <Button
                    label="Delete metadata"
                    onClick={async () => {
                      await deletePlaylist(playlistId, false);
                      navigate(Routes.Playlists);
                    }}
                  />

                  <Button
                    label="Delete all"
                    className="danger-button"
                    onClick={async () => {
                      await deletePlaylist(playlistId, true);
                      navigate(Routes.Playlists);
                    }}
                  />

                  <Button label="Cancel" onClick={() => setShowDeleteConfirm(!showDeleteConfirm)} />
                </div>
              )}
            </div>
          </div>
          {notice && <span role="alert">{notice}</span>}
          {!verified && (
            <span role="status">
              Couldn’t verify playlist status. Refresh to check missing videos.
            </span>
          )}
          <div className="cv-pl-meta">
            <PlaylistDates playlist={playlist} />
            {(!isCustomPlaylist || playlist.playlist_description) && (
              <details className="cv-pl-details">
                <summary>Playlist details</summary>
                {!isCustomPlaylist && (
                  <p>
                    Subscribe includes this playlist in subscription scans and gives its pending
                    videos high priority. Unsubscribing keeps saved files and queued downloads. Use
                    Download missing to queue gaps now.
                  </p>
                )}
                {!isCustomPlaylist && channel && (
                  <ChannelOverview
                    channelId={channel.channel_id}
                    channelname={channel.channel_name}
                    channelSubs={channel.channel_subs}
                    channelSubscribed={channel.channel_subscribed}
                    channelThumbUrl={channel.channel_thumb_url}
                    setRefresh={setRefresh}
                  />
                )}
                {playlist.playlist_description && (
                  <p>
                    <Linkify>{playlist.playlist_description}</Linkify>
                  </p>
                )}
              </details>
            )}
          </div>
        </section>
      </div>

      <div className={`boxed-content ${gridView}`}>
        {verified && <MissingVideos playlist={playlist} admin={!!isAdmin && !isCustomPlaylist} />}
        {!!saved.length && (
          <Filterbar
            playlistEntries={saved}
            onPlaySelected={ids => play(false, ids)}
            videos={videos ?? []}
            onDeleted={() => setRefresh(true)}
            viewStyle={ViewStyleNames.Home as ViewStyleNamesType} // its a list of videos, so ViewStyleNames.Home
            hideWatched={HideWatchedName.Playlist as HideWatchedType}
            showSort={false}
            showTypeFilter={true}
          />
        )}
      </div>

      <PlaybackRequest videoId={videoId && playable.has(videoId) ? videoId : null} />

      <div className={`boxed-content ${gridView}`}>
        <div className={`video-list ${viewStyle} ${gridViewGrid}`}>
          {!!saved.length && (
            <VideoList
              playback={playback}
              videoList={videos}
              viewStyle={viewStyle}
              playlistId={playlistId}
              showReorderButton={isCustomPlaylist}
              refreshVideoList={setRefresh}
            />
          )}
          {videoInPlaylistCount === 0 && (
            <>
              {isCustomPlaylist && (
                <p>
                  Try going to the <Link to={Routes.Library}>Library</Link> to add videos to this
                  playlist.
                </p>
              )}
              {!isCustomPlaylist && (
                <p>
                  Try going to the <Link to={Routes.Downloads}>downloads page</Link> to start the
                  scan and download tasks.
                </p>
              )}
            </>
          )}
        </div>
      </div>

      <div className="boxed-content">
        {!!saved.length && pagination && (
          <Pagination pagination={pagination} setPage={setCurrentPage} />
        )}
      </div>
    </Fragment>
  );
};

export default Playlist;
